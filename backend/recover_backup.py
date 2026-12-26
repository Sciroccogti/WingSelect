"""Emergency export of original XMP from SQLite; never modifies photo sidecars."""
import argparse
import sqlite3
from pathlib import Path

db_path = Path(__file__).resolve().parents[1] / "state" / "backups.sqlite3"
p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--export", type=int, metavar="BACKUP_ID")
p.add_argument("--output", type=Path)
a = p.parse_args()
if not db_path.is_file():
    p.error("No backup database")
with sqlite3.connect(db_path.as_uri()+"?mode=ro", uri=True) as db:
    if a.export is None:
        for bid, active, created, path in db.execute("SELECT id,active,created,raw_path FROM backups ORDER BY id"):
            print(bid, ("archived","active","restore pending")[active], created, path, sep="\t")
    else:
        if a.output is None:
            p.error("--output required")
        row = db.execute("SELECT original_xmp FROM backups WHERE id=?", (a.export,)).fetchone()
        if not row:
            p.error("Unknown backup ID")
        # Refuse to overwrite any existing file; use a separate recovery folder.
        with a.output.open("xb") as f:
            f.write(row[0])
        print("Original XMP exported to:", a.output)
