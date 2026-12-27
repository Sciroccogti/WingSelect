"""Read-only burst grouping, near-duplicate suggestions and relative subject ranking."""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import math
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from crop_core import Skip, atomic_write
from detector import Detector, embedded_preview
from focus import exiftool_path, read_metadata, normalized_path, tag_values

MAX_GROUP = 80
BATCH_SIZE = 64
TAGS = ("DateTimeOriginal", "SubSecDateTimeOriginal", "SubSecTimeOriginal",
        "SerialNumber", "InternalSerialNumber", "BodySerialNumber", "Model")

@dataclass(frozen=True)
class Options:
    subject: str
    device: str
    mode: str
    confidence: float
    gap: float
    group_similarity: float
    duplicate_similarity: float
    top_n: int
    create_groups: bool = True

    def __post_init__(self):
        if self.subject not in ("airplane", "bird") or self.device not in ("auto", "gpu", "cpu") or self.mode not in ("fast", "balanced", "thorough"):
            raise ValueError("Invalid burst subject or inference options")
        if not (.05 <= self.confidence <= .95 and .05 <= self.gap <= 10 and
                .40 <= self.group_similarity <= .95 and
                max(.75, self.group_similarity) <= self.duplicate_similarity <= 1 and
                isinstance(self.top_n, int) and 1 <= self.top_n <= 20):
            raise ValueError("Invalid burst thresholds")

def parse_manifest(job):
    lines = (job / "manifest.txt").read_text(encoding="utf-8-sig").splitlines()
    if len(lines) < 11 or lines[0] != "AIRSHOWBURST1":
        raise ValueError("Incomplete burst job manifest")
    subject, device, mode, confidence, gap, group_sim, dup_sim, picks, create_groups = lines[1:10]
    if create_groups not in ("0", "1"):
        raise ValueError("Invalid collection option")
    options = Options(subject, device, mode, float(confidence), float(gap),
                      float(group_sim), float(dup_sim), int(picks), create_groups == "1")
    return options, [Path(p) for p in lines[10:]]

def unique_tag(meta, name):
    vals = {str(v).strip() for v in tag_values(meta, name) if v is not None and str(v).strip()}
    return next(iter(vals)) if len(vals) == 1 else None

def capture_time(meta):
    """EXIF camera wall clock (not filesystem time); keep available subsecond precision."""
    composite = unique_tag(meta, "SubSecDateTimeOriginal")
    value = composite or unique_tag(meta, "DateTimeOriginal")
    if not value:
        return None, "", False
    # EXIF dates traditionally use colons; timezone offsets do not affect within-camera grouping.
    matched = re.fullmatch(r"(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?(?:Z|[+-]\d{2}:?\d{2})?", value)
    if not matched:
        return None, value, False
    try:
        capture = dt.datetime(*map(int, matched.groups()[:6]))
        timestamp = calendar.timegm(capture.timetuple())
    except (ValueError, OverflowError):
        return None, value, False
    subsecs = matched.group(7) or unique_tag(meta, "SubSecTimeOriginal")
    precise = bool(subsecs and re.fullmatch(r"\d+", subsecs))
    fraction = float("0." + subsecs[:9]) if precise else 0.0
    return timestamp + fraction, capture.strftime("%Y:%m:%d %H:%M:%S") + ("."+subsecs[:9] if precise else ""), precise

def camera_stream(meta, path):
    # Different cameras should not be connected by coincident times.
    # If no reliable serial, also partition by folder to limit false association.
    model = unique_tag(meta, "Model") or ""
    serial = (unique_tag(meta, "SerialNumber") or unique_tag(meta, "BodySerialNumber")
              or unique_tag(meta, "InternalSerialNumber"))
    if serial and not re.fullmatch(r"[0\s-]+", serial):
        return model, "serial:"+serial
    return (model, "folder:"+normalized_path(Path(path).parent)) if model else None

@dataclass
class Features:
    gray: np.ndarray
    color: np.ndarray
    aspect: float
    bbox: tuple[float, float, float, float]  # relative center x/y, width/height
    count: int
    sharpness: float
    edge: bool
    pixels: int

@dataclass
class Photo:
    index: int
    path: Path
    time: float | None = None
    timestamp: str = ""
    precise: bool = False
    stream: tuple | None = None
    feature: Features | None = None
    status: str = "review"
    note: str = ""
    preview: str = ""
    group: int = 0
    rank: int = 0
    score: float | None = None
    duplicate_of: int | None = None
    duplicate_similarity: float | None = None
    anchor_similarity: float | None = None

def distinct_boxes(boxes, w, h):
    """Remove tile detections of the same object using overlap, not proximity."""
    valid=[]
    for box in boxes:
        if len(box)!=4 or not all(math.isfinite(float(v)) for v in box):
            continue
        l,t,r,b=map(float,box)
        l,t=max(0,l),max(0,t); r,b=min(w,r),min(h,b)
        if r-l>=8 and b-t>=8:
            valid.append((l,t,r,b))
    area=lambda b:(b[2]-b[0])*(b[3]-b[1])
    kept=[]
    for box in sorted(valid,key=area,reverse=True):
        duplicate=False
        for prior in kept:
            intersect=max(0,min(box[2],prior[2])-max(box[0],prior[0]))*max(0,min(box[3],prior[3])-max(box[1],prior[1]))
            if intersect/(area(prior)+area(box)-intersect) >= .55 or intersect/area(box) >= .90:
                duplicate=True
                break
        if not duplicate: kept.append(box)
    return kept

def image_sharpness(patch):
    """JPEG-based local edge detail proxy; not a calibrated focus or blur test."""
    # Use native pixels, bounded to avoid spending time on very large subjects.
    if max(patch.size) > 512:
        patch=patch.copy()
        patch.thumbnail((512,512),Image.Resampling.LANCZOS)
    g=np.asarray(patch.convert("L").filter(ImageFilter.GaussianBlur(.65)),dtype=np.float32)
    if min(g.shape)<8:
        return 0.0
    center=g[1:-1,1:-1]
    lap=np.abs(g[1:-1,:-2]+g[1:-1,2:]+g[:-2,1:-1]+g[2:,1:-1]-4*center)
    # Use the strongest edge responses rather than averaging blank sky.
    arr=lap.ravel()
    k=max(1,round(arr.size*.10))
    strongest=np.partition(arr,arr.size-k)[-k:]
    return float(np.sqrt(np.mean(strongest**2)))

def features(image, boxes):
    w,h=image.size
    boxes=distinct_boxes(boxes,w,h)
    if not boxes:
        raise Skip("No target detected")
    l=min(b[0] for b in boxes); t=min(b[1] for b in boxes)
    r=max(b[2] for b in boxes); b=max(b[3] for b in boxes)
    # A tiny detection cannot supply reliable shape or edge information.
    largest=max(boxes,key=lambda box:(box[2]-box[0])*(box[3]-box[1]))
    if min(largest[2]-largest[0],largest[3]-largest[1])<24 or min(r-l,b-t)<24:
        raise Skip("Subject too small for reliable similarity/quality")
    patch=image.crop((math.floor(l),math.floor(t),math.ceil(r),math.ceil(b)))
    # Descriptor resize is for matching only; never resample RAW or output a crop.
    thumb=patch.resize((48,48),Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(.6))
    gray=np.asarray(thumb.convert("L"),dtype=np.float32)/255
    gray=gray-gray.mean()
    norm=float(np.linalg.norm(gray))
    if norm < .8:  # near-uniform patch: high similarity would be unreliable
        raise Skip("Insufficient subject contrast for similarity")
    color=np.asarray(thumb.resize((12,12),Image.Resampling.BILINEAR).convert("RGB"),dtype=np.float32)/255
    # For a formation, score detail inside each target box rather than the sky between them.
    detail=[]
    for a,c,d,e in boxes:
        if min(d-a,e-c)<24:
            continue
        sub=image.crop((math.floor(a),math.floor(c),math.ceil(d),math.ceil(e)))
        detail.append(image_sharpness(sub))
    edge=any(min(a,c,w-d,h-e)<=max(2,.003*min(w,h)) for a,c,d,e in boxes)
    return Features(gray/norm,color,(r-l)/(b-t),((l+r)/(2*w),(t+b)/(2*h),(r-l)/w,(b-t)/h),
                    len(boxes),float(np.median(detail)),edge,int(sum((d-a)*(e-c) for a,c,d,e in boxes)))

def similarity(a, b):
    if a is None or b is None: return 0.0
    shape=(1+float(np.clip(np.sum(a.gray*b.gray),-1,1)))/2
    color=1-float(np.mean(np.abs(a.color-b.color)))
    aspect=min(a.aspect/b.aspect,b.aspect/a.aspect)
    return max(0.0,min(1.0,.80*shape+.15*color+.05*aspect))

def duplicate_candidate(a,b,threshold):
    """Extra geometry checks preserve poses, distinct subjects and large framing changes."""
    if not a or not b or a.count!=b.count:
        return None
    if abs(a.bbox[0]-b.bbox[0])>.14 or abs(a.bbox[1]-b.bbox[1])>.14:
        return None
    if min(a.bbox[2]/b.bbox[2],b.bbox[2]/a.bbox[2],a.bbox[3]/b.bbox[3],b.bbox[3]/a.bbox[3])<.75:
        return None
    sim=similarity(a,b)
    return sim if sim+1e-9>=threshold else None

def burst_groups(photos,options):
    """Group only eligible photos from one camera stream; bounded and non-transitive."""
    by_stream={}
    for p in photos:
        if p.feature is not None and p.time is not None and p.stream is not None:
            by_stream.setdefault(p.stream,[]).append(p)
    result=[]
    for members in by_stream.values():
        members.sort(key=lambda p:(p.time,p.path.name.casefold(),p.index))
        current=[]
        for p in members:
            if current:
                close=p.time-current[-1].time<=options.gap+1e-7
                similar=(similarity(current[-1].feature,p.feature)>=options.group_similarity and
                         similarity(current[0].feature,p.feature)>=options.group_similarity)
                if not close or not similar or len(current)>=MAX_GROUP:
                    result.append(current)
                    current=[]
            current.append(p)
        if current: result.append(current)
    return sorted(result,key=lambda g:(g[0].time,g[0].index))

def recommend(photos,options,cancel=lambda:False):
    """Select top N distinct representatives per group, never reject or delete files."""
    groups=burst_groups(photos,options)
    for gid,group in enumerate(groups,1):
        if cancel(): raise InterruptedError("Canceled during ranking")
        # Penalize likely clipping mildly, not as proof of clipping. Relative detail
        # is the main rank criterion. Larger subject breaks otherwise equal ranks.
        merit=lambda p:p.feature.sharpness*(.85 if p.feature.edge else 1)
        ordered=sorted(group,key=lambda p:(-merit(p),-p.feature.pixels,p.index))
        peak=max(merit(p) for p in ordered)
        representatives=[]
        for rank,p in enumerate(ordered,1):
            p.group=gid
            p.rank=rank
            p.anchor_similarity=similarity(group[0].feature,p.feature)
            p.score=100*merit(p)/peak if peak>0 else None
            # Compare to better *representatives*, not to another duplicate:
            # prevents A~B~C single-link chaining when A is different from C.
            candidates=[]
            for rep in representatives:
                sim=duplicate_candidate(p.feature,rep.feature,options.duplicate_similarity)
                if sim is not None: candidates.append((sim,rep))
            if candidates:
                sim,rep=max(candidates,key=lambda pair:pair[0])
                p.status="duplicate"
                p.duplicate_of=rep.index
                p.duplicate_similarity=sim
                p.note="Visually similar candidate; review before discarding"
            else:
                representatives.append(p)
                p.status="recommended" if len(representatives)<=options.top_n else "alternate"
                p.note="Relative subject-detail ranking; not an absolute focus score"
    return groups

def run_burst_job(root,job,paths,options,cancel):
    exe=exiftool_path(root)
    det=Detector(root/"models"/"yolo11s.pt", options.confidence, options.mode, options.device,
                 options.subject, "largest" if options.subject=="bird" else "all")
    photos=[Photo(i,path) for i,path in enumerate(paths,1)]
    seen=set()
    processed=0
    canceled=False
    total=len(photos)
    def progress():
        atomic_write(job/"progress.txt",f"{processed}\n{total}\n".encode())
    progress()
    for start in range(0,total,BATCH_SIZE):
        if cancel():
            canceled=True
            break
        batch=photos[start:start+BATCH_SIZE]
        try:
            meta=read_metadata(exe,[p.path for p in batch],job,extra_tags=TAGS)
            metadata_error=None
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as e:
            # Keep affected photos in manual review instead of losing the entire job.
            meta={}
            metadata_error=f"Capture metadata read failed: {e}"
        for p in batch:
            if cancel():
                canceled=True
                break
            try:
                key=normalized_path(p.path)
                if key in seen:
                    raise Skip("Repeated input path")
                seen.add(key)
                if not p.path.is_file() or p.path.suffix.lower()!=".arw":
                    raise Skip("Not an accessible ARW")
                if metadata_error: raise Skip(metadata_error)
                tags=meta.get(key,{})
                p.time,p.timestamp,p.precise=capture_time(tags)
                p.stream=camera_stream(tags,p.path)
                if p.time is None or p.stream is None:
                    raise Skip("Capture time or camera metadata missing; manual review")
                image=embedded_preview(p.path)
                try:
                    p.preview=image.info.get("airshow_preview_source","embedded preview")
                    _,_,boxes=det.detect_image(image,cancel)
                    p.feature=features(image,boxes)
                finally:
                    image.close()
                p.note="Analyzed"
            except InterruptedError:
                canceled=True
                break
            except Skip as e:
                p.note=str(e)
            except Exception as e:
                p.note=f"{type(e).__name__}: {e}"
            processed+=1
            progress()
        if canceled: break
    if cancel(): canceled=True
    groups=[]
    if not canceled:
        try:
            groups=recommend(photos,options,cancel)
        except InterruptedError:
            canceled=True
    if canceled or cancel():
        canceled=True
        groups=[]
        for p in photos:
            p.status="review"
            p.group=p.rank=0
            p.score=p.duplicate_of=p.duplicate_similarity=p.anchor_similarity=None
            p.note="Job canceled; no recommendation made"
    counts={name:0 for name in ("recommended","duplicate","alternate","review")}
    with (job/"report.tsv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f,delimiter="\t")
        writer.writerow(["index","status","group","rank","relative_score","sharpness_proxy","duplicate_of_index",
                         "duplicate_similarity","group_anchor_similarity","capture_time","subsecond","subject_pixels","edge_warning","preview","path","detail"])
        for p in photos:
            counts[p.status]+=1
            feat=p.feature
            writer.writerow([p.index,p.status,p.group or "",p.rank or "",f"{p.score:.1f}" if p.score is not None else "",
                             f"{feat.sharpness:.3f}" if feat else "",p.duplicate_of or "",
                             f"{p.duplicate_similarity:.4f}" if p.duplicate_similarity is not None else "",
                             f"{p.anchor_similarity:.4f}" if p.anchor_similarity is not None else "",
                             p.timestamp,"yes" if p.precise else "no",feat.pixels if feat else "",
                             "yes" if feat and feat.edge else "",p.preview,str(p.path),p.note])
    for name in counts:
        atomic_write(job/(name+".txt"),"".join(f"{p.index}\n" for p in photos if p.status==name).encode())
    # One line per group member; singletons do not need individual collections.
    atomic_write(job/"groups.txt","".join(f"{g[0].group}\t{p.index}\n" for g in groups if len(g)>1 for p in g).encode())
    summary=[f"Subject: {options.subject}",f"Device: {det.description}",f"Processed: {processed}/{total}",
             f"Burst groups (2+ photos): {sum(len(g)>1 for g in groups)}",
             f"Single photos: {sum(len(g)==1 for g in groups)}",
             f"Recommended: {counts['recommended']}",f"Similar candidates: {counts['duplicate']}",
             f"Other distinct candidates: {counts['alternate']}",f"Manual review: {counts['review']}",
             f"Gap: {options.gap}s; group similarity: {options.group_similarity:.3f}; duplicate similarity: {options.duplicate_similarity:.3f}",
             f"Distinct picks per group: {options.top_n}",f"Report: {job/'report.tsv'}"]
    if canceled: summary.insert(0,"Canceled: no recommendations created")
    atomic_write(job/"summary.txt",("\n".join(summary)+"\n").encode("utf-8"))
    return 0
