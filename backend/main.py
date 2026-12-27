"""Airshow Select worker. Invoked by Lightroom through a UTF-8 job manifest."""
from __future__ import annotations
import argparse
import contextlib
import csv
import json
import os
import sqlite3
import sys
import traceback
from pathlib import Path

from crop_core import (Skip, atomic_write, check_geometry, crop_fields,
                       equivalent, find_sidecar, parse_xmp, patch,
                       rect_for_boxes, snapshot)

ROOT = Path(__file__).resolve().parents[1]
# Backup stays with the installation, independent of individual job directories.
STATE = ROOT / "state"

@contextlib.contextmanager
def single_instance():
    STATE.mkdir(exist_ok=True)
    with (STATE / "worker.lock").open("a+b") as f:
        f.seek(0, 2)
        if f.tell() == 0:
            f.write(b"0"); f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise RuntimeError("Another Airshow Select job is running.") from e
        yield

def open_db(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA synchronous=FULL")
    db.execute("""CREATE TABLE IF NOT EXISTS backups (
        id INTEGER PRIMARY KEY, raw_path TEXT NOT NULL, size INTEGER NOT NULL,
        mtime INTEGER NOT NULL, original TEXT NOT NULL, applied TEXT NOT NULL,
        original_xmp BLOB NOT NULL, active INTEGER NOT NULL DEFAULT 1,
        created TEXT DEFAULT CURRENT_TIMESTAMP)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_active
                  ON backups(raw_path) WHERE active<>0""")
    return db

def identity(raw):
    info = raw.stat()
    return os.path.normcase(str(raw.resolve())), info.st_size, info.st_mtime_ns

def active_backup(db, key):
    return db.execute("""SELECT id,size,mtime,original,applied,active
                       FROM backups WHERE raw_path=? AND active<>0""", (key,)).fetchone()

def inspect(raw):
    if raw.suffix.lower() != ".arw" or not raw.is_file():
        raise Skip("Not an accessible ARW")
    xmp = find_sidecar(raw)
    data = xmp.read_bytes()
    tree, desc, descs = parse_xmp(data)
    return xmp, data, tree, desc, descs

def apply_one(db, raw, detector, margin, ratio, cancel):
    key, size, mtime = identity(raw)
    xmp, data, tree, desc, descs = inspect(raw)
    check_geometry(desc, descs)
    original = snapshot(desc)
    active = active_backup(db, key)
    if active:
        bid, saved_size, saved_mtime, old_json, old_applied, phase = active
        old = json.loads(old_json)
        if phase == 2 and (saved_size, saved_mtime) == (size, mtime) and (
                original == old or equivalent(original, old)):
            # A previous restore is reflected in the freshly saved sidecar.
            with db:
                db.execute("UPDATE backups SET active=0 WHERE id=?", (bid,))
        else:
            raise Skip("Already has an active backup. Restore first.")
    w, h, boxes = detector.detect(raw, cancel)
    rect = rect_for_boxes(boxes, w, h, margin, ratio)
    if (rect[2]-rect[0])*(rect[3]-rect[1]) > 0.97:
        raise Skip("Subject occupies nearly full image; crop unnecessary")
    applied = crop_fields(rect)
    if equivalent(original, applied):
        raise Skip("Existing crop already matches detected subject")
    if cancel():
        raise InterruptedError()
    new_data = patch(tree, desc, applied)
    if xmp.read_bytes() != data:
        raise Skip("XMP was changed during detection")
    if identity(raw) != (key, size, mtime):
        raise Skip("RAW was changed during detection")
    # Commit the complete original XMP and crop fields before replacing the sidecar.
    with db:
        row = db.execute("""INSERT INTO backups
            (raw_path,size,mtime,original,applied,original_xmp) VALUES (?,?,?,?,?,?)""",
            (key, size, mtime, json.dumps(original), json.dumps(applied), data))
        backup_id = row.lastrowid
    try:
        atomic_write(xmp, new_data, expected=data)
    except Exception:
        # Only retire the backup if the original XMP can be confirmed unchanged.
        if xmp.is_file() and xmp.read_bytes() == data:
            with db:
                db.execute("UPDATE backups SET active=0 WHERE id=?", (backup_id,))
        raise
    return f"{w}x{h}; {len(boxes)} boxes used; crop {rect}; {getattr(detector, 'last_scene', '')}; preview={getattr(detector, 'last_preview', '')}"

def restore_one(db, raw):
    key, size, mtime = identity(raw)
    rec = active_backup(db, key)
    if not rec:
        raise Skip("No active Airshow Select backup")
    bid, saved_size, saved_mtime, original_json, applied_json, phase = rec
    if (size, mtime) != (saved_size, saved_mtime):
        raise Skip("RAW identity changed; backup retained for manual review")
    xmp, data, tree, desc, descs = inspect(raw)
    check_geometry(desc, descs)
    original, applied = json.loads(original_json), json.loads(applied_json)
    current = snapshot(desc)
    # Protect crops changed by the photographer since applying our temporary crop.
    if current == original or equivalent(current, original):
        with db:
            db.execute("UPDATE backups SET active=0 WHERE id=?", (bid,))
        return "Original crop already present; backup archived"
    if not equivalent(current, applied):
        raise Skip("Current crop differs from Airshow crop; backup retained")
    new_data = patch(tree, desc, original)
    atomic_write(xmp, new_data, expected=data)
    # Keep a pending backup until a later fresh XMP confirms the restore.
    # If Lightroom accidentally overwrites this change before importing it, retry.
    with db:
        db.execute("UPDATE backups SET active=2 WHERE id=?", (bid,))
    return "Original crop restored; current rating and other XMP retained"

def scan_one(raw, detector, margin, ratio, cancel):
    if raw.suffix.lower() != ".arw" or not raw.is_file():
        raise Skip("Not an accessible ARW")
    w, h, boxes = detector.detect(raw, cancel)
    rect = rect_for_boxes(boxes, w, h, margin, ratio)
    return f"{w}x{h}; {len(boxes)} boxes used; proposed crop {rect}; {getattr(detector, 'last_scene', '')}; preview={getattr(detector, 'last_preview', '')}"

def manifest(job, extended=False, with_thresholds=False):
    lines = (job / "manifest.txt").read_text(encoding="utf-8-sig").splitlines()
    scene = "all"
    scene_minimum, scene_gap = .65, .15
    if lines and lines[0] == "AIRSHOWSELECT4":
        if len(lines) < 13:
            raise ValueError("Incomplete version 4 job manifest")
        op, margin, conf, mode, ratio, device, subject, targets, scene, scene_minimum, scene_gap = lines[1:12]
        paths = lines[12:]
        scene_minimum, scene_gap = float(scene_minimum), float(scene_gap)
    elif lines and lines[0] == "AIRSHOWSELECT3":
        if len(lines) < 11:
            raise ValueError("Incomplete version 3 job manifest")
        op, margin, conf, mode, ratio, device, subject, targets, scene = lines[1:10]
        paths = lines[10:]
    elif lines and lines[0] == "AIRSHOWSELECT2":
        if len(lines) < 10:
            raise ValueError("Incomplete version 2 job manifest")
        op, margin, conf, mode, ratio, device, subject, targets = lines[1:9]
        paths = lines[9:]
    else:
        # v0.1 jobs are always airplane/all subjects.
        if len(lines) < 7:
            raise ValueError("Incomplete version 1 job manifest")
        op, margin, conf, mode, ratio, device = lines[:6]
        subject, targets, paths = "airplane", "all", lines[6:]
    margin, conf = float(margin), float(conf)
    if op not in ("scan", "apply", "restore", "focus") or not 0 <= margin <= .8 or not .05 <= conf <= .95:
        raise ValueError("Invalid mode or options")
    if mode not in ("fast", "balanced", "thorough") or ratio not in ("original", "free") or device not in ("auto", "gpu", "cpu"):
        raise ValueError("Invalid detection options")
    if subject not in ("airplane", "bird") or targets not in ("all", "largest"):
        raise ValueError("Invalid subject or target policy")
    if scene not in ("all", "flight") or (scene == "flight" and subject != "airplane"):
        raise ValueError("Invalid scene filter")
    if not .25 <= scene_minimum <= 1 or not 0 <= scene_gap <= 1:
        raise ValueError("Invalid scene thresholds")
    base = (op, margin, conf, mode, ratio, device, subject, targets)
    if extended: base += (scene,)
    if with_thresholds: base += (scene_minimum, scene_gap)
    return base + ([Path(p) for p in paths],)

def run_job(job):
    with (job / "manifest.txt").open(encoding="utf-8-sig") as f:
        burst_job = f.readline().strip() == "AIRSHOWBURST1"
    if burst_job:
        from burst import parse_manifest, run_burst_job
        options, paths = parse_manifest(job)
        with single_instance():
            return run_burst_job(ROOT,job,paths,options,lambda: (job / "cancel").exists())
    op, margin, conf, mode, ratio, device, subject, targets, scene, scene_minimum, scene_gap, paths = manifest(job, extended=True, with_thresholds=True)
    cancel = lambda: (job / "cancel").exists()
    if op == "focus":
        from focus import run_focus_job
        with single_instance():
            return run_focus_job(ROOT, job, paths, conf, device, subject, cancel)
    changed = []
    counts = {"ok": 0, "skip": 0, "error": 0}
    device_name = "not needed"
    detector = None
    # BOM for convenient Excel/Notepad display.
    with single_instance(), contextlib.closing(open_db(STATE / "backups.sqlite3")) as db, \
            (job / "report.tsv").open("w", encoding="utf-8-sig", newline="") as f, \
            (job / "changed.txt").open("w", encoding="ascii") as changed_f:
        out = csv.writer(f, delimiter="\t")
        out.writerow(["index", "status", "path", "detail"])
        if op != "restore":
            from detector import Detector
            detector = Detector(ROOT / "models" / "yolo11s.pt", conf, mode, device, subject, targets)
            device_name = detector.description
            if scene == "flight":
                from scene import SceneClassifier, FlightOnlyDetector
                classifier = SceneClassifier(ROOT / "models", device)
                detector = FlightOnlyDetector(detector, classifier, scene_minimum, scene_gap)
        seen = set()
        for index, raw in enumerate(paths, 1):
            if cancel():
                break
            atomic_write(job / "progress.txt", f"{index-1}\n{len(paths)}\n".encode())
            try:
                norm = os.path.normcase(str(raw.resolve()))
                if norm in seen:
                    raise Skip("Duplicate source path")
                seen.add(norm)
                if op == "scan":
                    detail = scan_one(raw, detector, margin, ratio, cancel)
                elif op == "apply":
                    detail = apply_one(db, raw, detector, margin, ratio, cancel)
                else:
                    detail = restore_one(db, raw)
                status = "ok"
                if op != "scan":
                    changed.append(index)
                    changed_f.write(f"{index}\n")
                    changed_f.flush()
            except InterruptedError:
                break
            except Skip as e:
                status, detail = "skip", str(e)
            except Exception as e:
                status, detail = "error", f"{type(e).__name__}: {e}"
            counts[status] += 1
            out.writerow([index, status, str(raw), detail])
            f.flush()
            atomic_write(job / "progress.txt", f"{index}\n{len(paths)}\n".encode())
    lines = [f"Operation: {op}"]
    if op != "restore":
        lines += [f"Subject: {subject}", f"Targets: {targets}",
                  f"Mode: {mode}", f"Confidence: {conf}", f"Margin: {margin:.0%}", f"Scene filter: {scene}"]
    if scene == "flight" and op != "restore":
        lines += [f"Flight minimum: {scene_minimum:.3f}", f"Flight lead gap: {scene_gap:.3f}"]
    lines += [f"Success: {counts['ok']}",
             f"Skipped: {counts['skip']}", f"Errors: {counts['error']}",
             f"Not processed: {len(paths)-sum(counts.values())}",
             f"Device: {device_name}", f"Report: {job / 'report.tsv'}"]
    atomic_write(job / "summary.txt", ("\n".join(lines)+"\n").encode("utf-8"))
    return 0

def setup_model():
    import torch
    from ultralytics import YOLO
    models = ROOT / "models"
    models.mkdir(exist_ok=True)
    os.chdir(models)
    model_path = models / "yolo11s.pt"
    if not model_path.is_file():
        # Ultralytics downloads its official weights here on the initial setup only.
        YOLO("yolo11s.pt")
    YOLO(str(model_path))
    print("PyTorch:", torch.__version__, "CUDA:", torch.version.cuda)
    if torch.cuda.is_available():
        print("GPU:", torch.cuda.get_device_name(0))
        print("CUDA test:", (torch.ones(8, device="cuda")*2).sum().item())
    else:
        print("CUDA unavailable; CPU fallback is available but much slower.")
    return 0

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup", action="store_true")
    parser.add_argument("--setup-scene", action="store_true")
    parser.add_argument("--setup-focus", action="store_true")
    parser.add_argument("job", nargs="?")
    args = parser.parse_args()
    if args.setup_scene:
        from scene import setup_scene
        setup_scene(ROOT/"models")
        return 0
    if args.setup_focus:
        from focus import setup_focus
        setup_focus(ROOT)
        return 0
    if args.setup:
        return setup_model()
    if not args.job:
        parser.error("job directory required")
    job = Path(args.job)
    try:
        return run_job(job)
    except Exception:
        err = traceback.format_exc()
        (job / "error.txt").write_text(err, encoding="utf-8")
        print(err, file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
