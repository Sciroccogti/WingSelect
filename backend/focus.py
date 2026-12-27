"""Read-only Sony AF location matching using segmentation contours and EXIF MakerNotes."""
from __future__ import annotations
import csv
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from crop_core import atomic_write, Skip
from detector import class_ids, embedded_preview

def exiftool_path(root):
    for p in (root/"tools"/"exiftool.exe",root/"tools"/"exiftool"/"exiftool.exe"):
        if p.is_file(): return str(p)
    exe=shutil.which("exiftool") or shutil.which("exiftool.exe")
    if not exe:
        raise RuntimeError("ExifTool missing: install with winget or copy portable version with exiftool_files into tools.")
    return exe

def normalized_path(path):
    return os.path.normcase(os.path.abspath(os.fspath(path)))

def read_metadata(exe, paths, job, extra_tags=()):
    """Read a bounded batch using a UTF-8 argfile (never any write options)."""
    fd, name = tempfile.mkstemp(dir=job, prefix="af-",suffix=".args")
    argfile=Path(name)
    try:
        with os.fdopen(fd,"w",encoding="utf-8",newline="\n") as f:
            for p in paths:
                full=os.path.abspath(os.fspath(p))
                if "\n" in full or "\r" in full: raise ValueError("Unsupported newline in path")
                f.write(full+"\n")
        args=[exe,"-charset","filename=UTF8","-j","-G1","-a",
              "-FocusLocation","-FocusFrameSize","-FocusMode","-FocusMode2","-FocusMode3",
              "-Orientation","-Model"] + ["-"+tag for tag in extra_tags if tag!="Model"] + ["-@",str(argfile)]
        proc=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            rows=json.loads(proc.stdout.decode("utf-8-sig"))
        except (ValueError, UnicodeError) as e:
            raise RuntimeError("ExifTool did not return JSON: "+proc.stderr.decode("utf-8","replace")[:400]) from e
        return {normalized_path(r["SourceFile"]):r for r in rows if "SourceFile" in r}
    finally:
        argfile.unlink(missing_ok=True)

def tag_values(meta, name):
    return [v for k,v in meta.items() if k.split(":")[-1].lower()==name.lower()]

def numbers(value, count):
    if isinstance(value,list): parts=value
    elif isinstance(value,str):
        if not re.fullmatch(r"\s*\d+(?:[\s,xX]+\d+)*\s*",value): return None
        parts=re.findall(r"\d+",value)
    else: return None
    try:
        vals=tuple(float(x) for x in parts)
    except (ValueError,TypeError): return None
    if len(vals)!=count or not all(math.isfinite(x) and x>=0 for x in vals): return None
    return vals

def focus_point(meta, w, h):
    """Return point in original preview pixels, or explicitly unknown.
    FocusLocation may fall back to image centre for cameras lacking actual AF data.
    """
    if not meta or tag_values(meta,"Error"):
        raise Skip("AF metadata unavailable")
    # Explicit MF (including MF assist) is not an autofocus confirmation.
    modes=tag_values(meta,"FocusMode")+tag_values(meta,"FocusMode2")+tag_values(meta,"FocusMode3")
    if any("manual" in str(v).lower() or str(v).strip().lower() in ("mf","dmf") for v in modes):
        raise Skip("Manual focus/DMF; AF position not reliable")
    values=[numbers(v,4) for v in tag_values(meta,"FocusLocation")]
    valid=[v for v in values if v is not None]
    if not valid or any(v!=valid[0] for v in valid):
        raise Skip("Missing or conflicting Sony FocusLocation")
    fw,fh,x,y=valid[0]
    if fw<100 or fh<100 or not (0<=x<fw and 0<=y<fh):
        raise Skip("Invalid AF coordinate dimensions")
    if abs((fw/fh)/(w/h)-1)>.025:
        raise Skip("AF frame aspect does not match embedded preview")
    frames=[numbers(v,2) for v in tag_values(meta,"FocusFrameSize")]
    positive=[a for a in frames if a and 0<a[0]<=fw and 0<a[1]<=fh]
    # A central point with no positive focus frame can be Sony's default location.
    if abs(x-fw/2)<=2 and abs(y-fh/2)<=2 and not positive:
        raise Skip("Central fallback possible; no recorded positive AF frame")
    # Exact center is conservatively unknown without AF frame metadata.
    return (x*w/fw,y*h/fh, (positive[0][0]*w/fw,positive[0][1]*h/fh) if positive else None)

def point_in_polygon(poly,x,y):
    """Even-odd point-in-polygon, including boundaries."""
    if len(poly)<3: return False
    inside=False
    j=len(poly)-1
    for i in range(len(poly)):
        ax,ay=map(float,poly[j]); bx,by=map(float,poly[i])
        cross=(bx-ax)*(y-ay)-(by-ay)*(x-ax)
        if abs(cross)<1e-5 and min(ax,bx)-1e-6<=x<=max(ax,bx)+1e-6 and min(ay,by)-1e-6<=y<=max(ay,by)+1e-6:
            return True
        if (ay>y)!=(by>y) and x<(bx-ax)*(y-ay)/(by-ay)+ax:
            inside=not inside
        j=i
    return inside

class FocusMatcher:
    def __init__(self,root,confidence,device,subject):
        import torch
        from ultralytics import YOLO
        weights=root/"models"/"yolo11s-seg.pt"
        if not weights.is_file(): raise RuntimeError("Segmentation weights missing. Run install_focus_model.bat.")
        self.device="0" if torch.cuda.is_available() and device!="cpu" else "cpu"
        if device=="gpu" and self.device=="cpu": raise RuntimeError("CUDA unavailable")
        self.description=torch.cuda.get_device_name(0) if self.device=="0" else "CPU"
        self.model=YOLO(str(weights))
        self.classes=class_ids(self.model.names,subject)
        self.confidence=confidence
    def masks(self,im):
        result=self.model.predict(source=im,imgsz=1280,conf=self.confidence,classes=self.classes,
                                  device=self.device,half=self.device!="cpu",verbose=False,max_det=100)[0]
        return [] if result.masks is None else [poly for poly in result.masks.xy if len(poly)>=3]
    def match(self,raw,meta,cancel):
        image=embedded_preview(raw)
        w,h=image.size
        x,y,frame=focus_point(meta,w,h)
        if cancel(): raise InterruptedError()
        polygons=self.masks(image)
        hit=any(point_in_polygon(p,x,y) for p in polygons)
        known=bool(polygons)
        if not hit and max(w,h)>1280:
            # A crop centred on the AF location improves tiny-target recall.
            # The frame is always inside the crop; no need to map masks into RAW pixels.
            l=max(0,min(w-1280,int(x-640))) if w>1280 else 0
            t=max(0,min(h-1280,int(y-640))) if h>1280 else 0
            if cancel(): raise InterruptedError()
            local=self.masks(image.crop((l,t,min(w,l+1280),min(h,t+1280))))
            known=known or bool(local)
            hit=any(point_in_polygon(p,x-l,y-t) for p in local)
        if cancel(): raise InterruptedError()
        note=f"AF centre=({x/w:.5f}, {y/h:.5f}); frame={frame}; preview={w}x{h}; source={image.info.get('airshow_preview_source','embedded preview')}"
        return ("hit" if hit else "miss" if known else "unknown"),note

def setup_focus(root):
    from ultralytics import YOLO
    models=root/"models"; models.mkdir(exist_ok=True)
    os.chdir(models)
    if not (models/"yolo11s-seg.pt").is_file(): YOLO("yolo11s-seg.pt")
    model=YOLO(str(models/"yolo11s-seg.pt"))
    class_ids(model.names,"airplane"); class_ids(model.names,"bird")
    print("Focus segmentation model ready")

def run_focus_job(root,job,paths,confidence,device,subject,cancel):
    exe=exiftool_path(root)
    matcher=FocusMatcher(root,confidence,device,subject)
    counts={"hit":0,"miss":0,"unknown":0,"error":0}
    hits=[]
    seen=set()
    with (job/"report.tsv").open("w",encoding="utf-8-sig",newline="") as f:
        out=csv.writer(f,delimiter="\t");out.writerow(["index","status","path","detail"])
        for start in range(0,len(paths),64):
            if cancel(): break
            batch=paths[start:start+64]
            metadata=read_metadata(exe,batch,job)
            for i,raw in enumerate(batch,start+1):
                if cancel(): break
                atomic_write(job/"progress.txt",f"{i-1}\n{len(paths)}\n".encode())
                try:
                    key=normalized_path(raw)
                    if key in seen: raise Skip("Duplicate source")
                    seen.add(key)
                    status,detail=matcher.match(raw,metadata.get(key),cancel)
                except InterruptedError: break
                except Skip as e: status,detail="unknown",str(e)
                except Exception as e: status,detail="error",f"{type(e).__name__}: {e}"
                counts[status]+=1
                if status=="hit": hits.append(i)
                out.writerow([i,status,str(raw),detail]);f.flush()
                atomic_write(job/"progress.txt",f"{i}\n{len(paths)}\n".encode())
    atomic_write(job/"hits.txt", "".join(f"{i}\n" for i in hits).encode())
    summary=[f"Subject: {subject}", f"AF centre on target: {counts['hit']}",
             f"AF centre outside detected target: {counts['miss']}",
             f"Unknown (not rejected): {counts['unknown']}",f"Errors: {counts['error']}",
             f"Not processed: {len(paths)-sum(counts.values())}",f"Device: {matcher.description}",
             f"Report: {job/'report.tsv'}"]
    atomic_write(job/"summary.txt",("\n".join(summary)+"\n").encode())
    return 0
