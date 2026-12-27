"""Detect birds or airplanes from the largest embedded JPEG; no RAW demosaic."""
from __future__ import annotations
import io
import math
from pathlib import Path
from crop_core import Skip

ROOT = Path(__file__).resolve().parents[1]
RAW_FALLBACK_FLAG = ROOT / "state" / "allow_raw_preview_fallback"

def aspect_matches(w, h, sw, sh):
    return min(w,h,sw,sh)>0 and abs((w/h)/(sw/sh)-1)<=0.025

def padded_sony_crop(sw, sh, cw, ch):
    """Recognize a near-full-size crop within a 512-aligned Sony RAW storage grid.
    Never use preview dimensions as proof of the effective RAW dimensions.
    Restrict to less than one tile of padding per axis; large intentional
    aspect-ratio or APS-C crops must still pass the normal guard.
    """
    return (sw>0 and sh>0 and sw%512==0 and sh%512==0
            and 0<cw<=sw and 0<ch<=sh
            and sw-cw<512 and sh-ch<512 and (cw,ch)!=(sw,sh)
            and cw/sw>=0.9 and ch/sh>=0.9)

def metadata_crop(path, sw, sh, notes):
    """Read explicit Sony/standard default crop size, not raw IFD image width."""
    import json
    import os
    import subprocess
    import tempfile
    from focus import exiftool_path, numbers, tag_values
    try:
        exe=exiftool_path(ROOT)
    except RuntimeError:
        notes.append("Crop metadata: ExifTool unavailable")
        return None
    full=os.path.abspath(os.fspath(path))
    if "\n" in full or "\r" in full:
        return None
    try:
        with tempfile.TemporaryDirectory(dir=ROOT,prefix="cropmeta-") as temp:
            args=Path(temp)/"path.args"
            args.write_text(full+"\n",encoding="utf-8")
            proc=subprocess.run([exe,"-charset","filename=UTF8","-j","-G1","-a",
                "-SonyCropSize","-DefaultCropSize","-@",str(args)],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            rows=json.loads(proc.stdout.decode("utf-8-sig"))
            if not rows or not isinstance(rows[0],dict): return None
            vals=tag_values(rows[0],"SonyCropSize")+tag_values(rows[0],"DefaultCropSize")
            parsed=[numbers(v,2) for v in vals]
            if not parsed or any(v is None or v!=parsed[0] for v in parsed):
                notes.append("Crop metadata missing or conflicting")
                return None
            cw,ch=map(int,parsed[0])
            notes.append(f"ExifTool crop={cw}x{ch}")
            return (cw,ch) if padded_sony_crop(sw,sh,cw,ch) else None
    except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
        notes.append("Crop metadata unreadable")
        return None

def effective_dimensions(path, sizes, sw, sh, notes):
    # Only correct the known block-padded Sony ARW case; a normal
    # rectangular RAW remains subject to the original aspect check.
    if path.suffix.lower()!=".arw" or sw%512 or sh%512:
        return sw,sh
    cw,ch=getattr(sizes,"crop_width",0) or 0,getattr(sizes,"crop_height",0) or 0
    if padded_sony_crop(sw,sh,cw,ch):
        notes.append(f"LibRaw crop={cw}x{ch}")
        return cw,ch
    return metadata_crop(path,sw,sh,notes) or (sw,sh)

def candidate_preview(data, sw, sh, source, notes):
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as im:
            w,h=im.size
            notes.append(f"{source}={w}x{h}")
            if im.format != "JPEG" or min(w,h)<320:
                return None
            if im.getexif().get(274,1)!=1 or not aspect_matches(w,h,sw,sh):
                return None
            image=im.convert("RGB")
            image.info["airshow_preview_source"]=source
            return image
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        notes.append(f"{source}=unreadable")
        return None

def alternate_previews(path, sw, sh, notes):
    """Try other independently extracted JPEG tags; never resize unequal aspect ratios."""
    import os
    import subprocess
    import tempfile
    from focus import exiftool_path
    try:
        exe=exiftool_path(ROOT)
    except RuntimeError:
        notes.append("ExifTool unavailable")
        return None
    best=None
    # A UTF-8 argfile avoids passing non-ASCII photo paths through the shell.
    with tempfile.TemporaryDirectory(dir=ROOT,prefix="preview-") as temp:
        args=Path(temp)/"path.args"
        full=os.path.abspath(os.fspath(path))
        if "\n" in full or "\r" in full:
            return None
        args.write_text(full+"\n",encoding="utf-8")
        for tag in ("JpgFromRaw","PreviewImage","OtherImage"):
            try:
                result=subprocess.run([exe,"-charset","filename=UTF8","-b","-"+tag,"-@",str(args)],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                if not result.stdout:
                    notes.append(f"{tag}=missing")
                    continue
                im=candidate_preview(result.stdout,sw,sh,tag,notes)
                if im is not None:
                    if best is None or im.width*im.height>best.width*best.height:
                        if best is not None: best.close()
                        best=im
                    else: im.close()
            except (OSError,subprocess.TimeoutExpired):
                notes.append(f"{tag}=extraction failed")
    return best

def embedded_preview(path: Path):
    from PIL import Image
    from arw_preview import direct_preview
    path=Path(path)
    notes=[]
    image,layout=direct_preview(path,candidate_preview,notes)
    if image is not None:
        return image

    def independent_fallback(reason):
        notes.append(reason)
        if layout is not None:
            image=alternate_previews(path,*layout.crop,notes)
            if image is not None: return image
        raise Skip("No verified preview; " + "; ".join(notes))

    try:
        import rawpy
    except ImportError:
        return independent_fallback("LibRaw/rawpy unavailable")
    try:
        try:
            raw = rawpy.imread(str(path))
        except (OSError, rawpy.LibRawIOError, UnicodeError):
            with path.open("rb") as f:
                raw = rawpy.imread(f)
    except (OSError, rawpy.LibRawError, UnicodeError, ValueError) as e:
        # A valid Sony file can use a compression type not supported by the
        # bundled LibRaw. Do not reject it before checking its independent JPEG.
        return independent_fallback(f"LibRaw open failed: {type(e).__name__}: {e}")
    with raw:
        sizes = raw.sizes
        if sizes.flip != 0:
            raise Skip("Rotated or mirrored RAW; skipped")
        sw,sh=sizes.width,sizes.height
        if not sw or not sh:
            raise Skip("Invalid RAW visible dimensions")
        original_sw,original_sh=sw,sh
        # Resolve the effective crop before trying previews; the correction
        # uses explicit crop metadata and is limited to padded Sony grids.
        sw,sh=effective_dimensions(Path(path),sizes,sw,sh,notes)
        corrected=(sw,sh)!=(original_sw,original_sh)
        source="LibRaw JPEG" if not corrected else f"LibRaw JPEG (effective crop {sw}x{sh})"
        try:
            preview=raw.extract_thumb()
            if preview.format==rawpy.ThumbFormat.JPEG:
                im=candidate_preview(preview.data,sw,sh,source,notes)
                if im is not None: return im
            else: notes.append("LibRaw preview not JPEG")
        except (rawpy.LibRawError,OSError,ValueError):
            notes.append("LibRaw preview unavailable")
        im=alternate_previews(path,sw,sh,notes)
        if im is not None: return im
        if RAW_FALLBACK_FLAG.is_file():
            # Explicit opt-in only. The pixel data is rendered into memory, not written back.
            try:
                rgb=raw.postprocess(half_size=True,user_flip=0,use_camera_wb=True,output_bps=8)
                im=Image.fromarray(rgb).convert("RGB")
                notes.append(f"half RAW={im.width}x{im.height}")
                if aspect_matches(im.width,im.height,sw,sh) and min(im.size)>=320:
                    im.info["airshow_preview_source"]="half-size RAW render"
                    return im
                im.close()
            except (rawpy.LibRawError,OSError,ValueError) as e:
                notes.append(f"half RAW failed: {type(e).__name__}")
        else:
            notes.append("half-size RAW fallback disabled")
        raise Skip("Preview and RAW aspect ratios differ or no usable preview; "
                   + f"RAW={original_sw}x{original_sh}; " 
                   + (f"effective={sw}x{sh}; " if corrected else "") + "; ".join(notes))

def positions(n, tile, stride):
    if n <= tile:
        return [0]
    starts = list(range(0, n-tile+1, stride))
    if starts[-1] != n-tile:
        starts.append(n-tile)
    return starts

SUBJECT_LABELS = {
    "airplane": frozenset(("airplane", "aeroplane", "aircraft")),
    "bird": frozenset(("bird",)),
}

def class_ids(names, subject):
    if subject not in SUBJECT_LABELS:
        raise ValueError(f"Unknown subject: {subject}")
    items = names.items() if isinstance(names, dict) else enumerate(names)
    result = [int(k) for k, v in items if str(v).strip().lower() in SUBJECT_LABELS[subject]]
    if not result:
        raise RuntimeError(f"Model has no {subject} class")
    return result

def select_targets(detections, width, height, policy):
    """Keep all detected subjects, or the largest valid box (confidence breaks ties).
    Inputs carry confidence; outputs are clipped 4-tuples for the crop geometry.
    Cropping the union is insensitive to duplicated overlapping tile detections.
    """
    if policy not in ("all", "largest"):
        raise ValueError(f"Unknown target policy: {policy}")
    valid = []
    for box in detections:
        if len(box) != 5 or not all(math.isfinite(float(v)) for v in box):
            continue
        x0, y0, x1, y1, conf = box
        x0, y0 = max(0., x0), max(0., y0)
        x1, y1 = min(float(width), x1), min(float(height), y1)
        if x1 > x0 and y1 > y0:
            valid.append((x0, y0, x1, y1, conf))
    if policy == "largest" and valid:
        valid = [max(valid, key=lambda b: ((b[2]-b[0])*(b[3]-b[1]), b[4]))]
    return [b[:4] for b in valid]

class Detector:
    def __init__(self, model_path: Path, confidence, mode, device, subject="airplane", targets="all"):
        import torch
        from ultralytics import YOLO
        if not model_path.is_file():
            raise RuntimeError("Model missing. Run install_windows.bat first.")
        self.device = "0" if torch.cuda.is_available() and device != "cpu" else "cpu"
        if device == "gpu" and self.device == "cpu":
            raise RuntimeError("CUDA unavailable. Run GPU test or choose CPU.")
        self.model = YOLO(str(model_path))
        self.classes = class_ids(self.model.names, subject)
        self.subject, self.targets = subject, targets
        self.confidence, self.mode = confidence, mode
        self.description = (torch.cuda.get_device_name(0) if self.device == "0"
                            else "CPU")
        if self.device == "0":
            self.description += " / CUDA " + str(torch.version.cuda)

    def predict(self, im):
        res = self.model.predict(source=im, imgsz=1280, conf=self.confidence,
                                 classes=self.classes, device=self.device,
                                 half=self.device != "cpu", verbose=False,
                                 max_det=100)[0]
        coords = res.boxes.xyxy.cpu().tolist()
        scores = res.boxes.conf.cpu().tolist()
        return [tuple(float(x) for x in b) + (float(c),) for b, c in zip(coords, scores)]

    def detect(self, path, cancel=lambda: False):
        return self.detect_image(embedded_preview(path), cancel)

    def detect_image(self, im, cancel=lambda: False):
        from PIL import Image
        w, h = im.size
        self.last_preview = im.info.get("airshow_preview_source","embedded preview")
        boxes = self.predict(im)
        if cancel():
            raise InterruptedError("Cancelled")
        # Fallback tiles at native-ish resolution (bounded longest edge for speed).
        # Thorough mode also checks tiles when global detected part of a formation.
        if self.mode == "thorough" or (self.mode == "balanced" and not boxes):
            s = min(1., 4096/max(w, h))
            tw, th = max(1, round(w*s)), max(1, round(h*s))
            img = im.resize((tw, th), Image.Resampling.LANCZOS) if s < 1 else im
            if max(tw, th) > 1280:
                for y in positions(th, 1280, 960):
                    for x in positions(tw, 1280, 960):
                        if cancel():
                            raise InterruptedError("Cancelled")
                        tile = img.crop((x,y,min(x+1280,tw),min(y+1280,th)))
                        for a,b,c,d,conf in self.predict(tile):
                            boxes.append(((a+x)*w/tw, (b+y)*h/th,
                                          (c+x)*w/tw, (d+y)*h/th, conf))
        if cancel():
            raise InterruptedError("Cancelled")
        return w, h, select_targets(boxes, w, h, self.targets)
