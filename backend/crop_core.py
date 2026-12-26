"""Pure geometry, XMP update and recovery helpers. Never opens RAW for writing."""
from __future__ import annotations

import io
import math
import os
import tempfile
import time
from pathlib import Path
from lxml import etree

CRS = "http://ns.adobe.com/camera-raw-settings/1.0/"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
TIFF = "http://ns.adobe.com/tiff/1.0/"
FIELDS = ("HasCrop", "CropTop", "CropLeft", "CropBottom", "CropRight",
          "CropAngle", "CropConstrainToWarp", "CropWidth", "CropHeight", "CropUnits")
PRIMARY = ("CropLeft", "CropTop", "CropRight", "CropBottom")

class Skip(Exception):
    pass

def tag(ns, key):
    return f"{{{ns}}}{key}"

def atomic_write(path: Path, data: bytes, expected: bytes | None = None):
    """Same-directory replace; check for unexpected concurrent changes first."""
    fd, name = tempfile.mkstemp(prefix=".airshow-", suffix=".tmp", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(6):
            if expected is not None and path.read_bytes() != expected:
                raise Skip("XMP was changed during processing; no overwrite")
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.08)
    finally:
        temp.unlink(missing_ok=True)

def parse_xmp(data: bytes):
    parser = etree.XMLParser(resolve_entities=False, no_network=True,
                             remove_blank_text=False, strip_cdata=False)
    tree = etree.parse(io.BytesIO(data), parser)
    if tree.docinfo.doctype:
        raise Skip("XMP with DTD is not supported")
    descs = tree.xpath("//rdf:RDF/rdf:Description", namespaces={"rdf": RDF})
    candidates = []
    for d in descs:
        if any(k.startswith("{" + CRS + "}") for k in d.attrib) or any(
                isinstance(c.tag, str) and c.tag.startswith("{" + CRS + "}") for c in d):
            candidates.append(d)
    if len(candidates) != 1:
        raise Skip("Expected exactly one Camera Raw description in saved XMP")
    d = candidates[0]
    if any(read_prop(other, CRS, k) is not None
           for other in descs if other is not d for k in FIELDS):
        raise Skip("Ambiguous crop settings")
    return tree, d, descs

def read_prop(desc, namespace, key):
    q = tag(namespace, key)
    nodes = desc.findall(q)
    if len(nodes) > 1 or (nodes and q in desc.attrib):
        raise Skip(f"Duplicate XMP property {key}")
    if nodes:
        node = nodes[0]
        if len(node) or node.attrib:
            raise Skip(f"Structured XMP property {key} not supported")
        return node.text or ""
    return desc.get(q)

def snapshot(desc):
    return {k: v for k in FIELDS if (v := read_prop(desc, CRS, k)) is not None}

def patch(tree, desc, values: dict):
    for k in FIELDS:
        q = tag(CRS, k)
        desc.attrib.pop(q, None)
        for child in desc.findall(q):
            desc.remove(child)
    for k, value in values.items():
        if k not in FIELDS:
            raise ValueError(k)
        desc.set(tag(CRS, k), str(value))
    return etree.tostring(tree, encoding="UTF-8", xml_declaration=False)

def nonzero(value, default=0.0):
    if value is None:
        return False
    try:
        return not math.isclose(float(value), default, abs_tol=1e-6)
    except ValueError:
        return True

def check_geometry(desc, descs):
    for d in descs:
        for ns in (TIFF, CRS):
            v = read_prop(d, ns, "Orientation")
            if v is not None and v.strip() != "1":
                raise Skip("Rotated or mirrored XMP orientation")
    if nonzero(read_prop(desc, CRS, "CropAngle")):
        raise Skip("Existing straighten angle; geometry not safe")
    for key, default in (
        ("PerspectiveVertical", 0), ("PerspectiveHorizontal", 0),
        ("PerspectiveRotate", 0), ("PerspectiveAspect", 0),
        ("PerspectiveScale", 100), ("PerspectiveX", 0), ("PerspectiveY", 0),
        ("PerspectiveUpright", 0), ("UprightTransformCount", 0),
    ):
        if nonzero(read_prop(desc, CRS, key), default):
            raise Skip(f"Existing geometry transform: {key}")

def rect_for_boxes(boxes, w, h, margin=0.20, ratio="original"):
    """Union of detections; margin per side; fit requested aspect inside image."""
    if not boxes or w <= 0 or h <= 0:
        raise Skip("No target detected")
    if not all(len(b) == 4 and all(math.isfinite(float(p)) for p in b)
               and b[2] > b[0] and b[3] > b[1] for b in boxes):
        raise Skip("Invalid detection box")
    x0 = max(0., min(b[0] for b in boxes))
    y0 = max(0., min(b[1] for b in boxes))
    x1 = min(float(w), max(b[2] for b in boxes))
    y1 = min(float(h), max(b[3] for b in boxes))
    if x1 <= x0 or y1 <= y0:
        raise Skip("Empty detection box")
    # Very small targets still have a minimum viewport, preventing extreme pixelation.
    bw, bh = x1-x0, y1-y0
    cw = min(w, max(bw*(1+2*margin), w*0.08))
    ch = min(h, max(bh*(1+2*margin), h*0.08))
    if ratio == "original":
        r = w/h
        cw = min(w, max(cw, ch*r))
        ch = cw/r
    cx, cy = (x0+x1)/2, (y0+y1)/2
    left = min(max(0., cx-cw/2), w-cw)
    top = min(max(0., cy-ch/2), h-ch)
    return (left/w, top/h, (left+cw)/w, (top+ch)/h)

def crop_fields(rect):
    l, t, r, b = rect
    if not (0 <= l < r <= 1.00000001 and 0 <= t < b <= 1.00000001):
        raise Skip("Crop outside valid normalized range")
    return {"HasCrop": "True", "CropLeft": f"{l:.7f}", "CropTop": f"{t:.7f}",
            "CropRight": f"{min(r,1):.7f}", "CropBottom": f"{min(b,1):.7f}",
            "CropAngle": "0", "CropConstrainToWarp": "0"}

def equivalent(a, b):
    # Compare essential shape after Lightroom rounds or adds optional properties.
    if str(a.get("HasCrop", "false")).lower() not in ("true", "1"):
        return False
    for k in PRIMARY + ("CropAngle",):
        av = a.get(k, "0" if k == "CropAngle" else None)
        bv = b.get(k, "0" if k == "CropAngle" else None)
        try:
            if not math.isclose(float(av), float(bv), abs_tol=2e-5, rel_tol=0):
                return False
        except (ValueError, TypeError):
            return False
    return True

def find_sidecar(raw: Path):
    xmp = raw.with_suffix(".xmp")
    if not xmp.is_file():
        raise Skip("Missing XMP: first save metadata in Lightroom (Ctrl+S)")
    if raw.with_suffix(".acr").exists():
        raise Skip("ACR additional sidecar detected: skipped for safety")
    if xmp.is_symlink():
        raise Skip("XMP symlink not supported")
    return xmp
