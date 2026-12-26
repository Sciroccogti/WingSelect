"""Detect birds or airplanes from the largest embedded JPEG; no RAW demosaic."""
from __future__ import annotations
import io
import math
from pathlib import Path
from crop_core import Skip

def embedded_preview(path: Path):
    import rawpy
    from PIL import Image
    try:
        raw = rawpy.imread(str(path))
    except (OSError, rawpy.LibRawIOError, UnicodeError):
        # LibRaw filename handling differs across Windows builds.
        with path.open("rb") as f:
            raw = rawpy.imread(f)
    with raw:
        sizes = raw.sizes
        if sizes.flip != 0:
            raise Skip("Rotated or mirrored RAW; skipped")
        preview = raw.extract_thumb()
        if preview.format != rawpy.ThumbFormat.JPEG:
            raise Skip("No embedded JPEG available; no RAW decoding fallback")
        with Image.open(io.BytesIO(preview.data)) as im:
            if im.getexif().get(274, 1) != 1:
                raise Skip("Rotated embedded JPEG; skipped")
            w, h = im.size
            if min(w, h) < 320:
                raise Skip("Embedded JPEG too small")
            sw, sh = sizes.width, sizes.height
            if not sw or not sh or abs((w/h)/(sw/sh) - 1) > 0.025:
                raise Skip("Preview and RAW aspect ratios differ")
            return im.convert("RGB")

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
