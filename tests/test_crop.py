import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from crop_core import *
from main import apply_one, restore_one, open_db, identity, active_backup, scan_one
from detector import positions

XMP = b'''<?xpacket begin="" id="test"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:tiff="http://ns.adobe.com/tiff/1.0/" crs:Version="16.0" crs:ProcessVersion="15.4" crs:Exposure2012="+0.55" crs:HasCrop="True" crs:CropLeft="0.02" crs:CropTop="0.04" crs:CropRight="0.92" crs:CropBottom="0.94" crs:CropAngle="0.0" xmp:Rating="2" tiff:Orientation="1">
<crs:ToneCurvePV2012><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>255, 255</rdf:li></rdf:Seq></crs:ToneCurvePV2012>
</rdf:Description>
</rdf:RDF>
</x:xmpmeta><?xpacket end="w"?>'''

class FakeDetector:
    def detect(self, path, cancel):
        return 6000, 4000, [(4200,1900,4600,2100), (4700,2050,4900,2180)]

class TestGeometry(unittest.TestCase):
    def test_center_and_aspect(self):
        rect = rect_for_boxes([(4200,1900,4600,2100), (4700,2050,4900,2180)],6000,4000)
        self.assertAlmostEqual(rect[2]-rect[0], rect[3]-rect[1])
        self.assertLessEqual(rect[0]*6000, 4200)
        self.assertGreaterEqual(rect[2]*6000, 4900)
    def test_edges(self):
        for box in [(0,0,80,40), (5920,3960,6000,4000), (0,3960,80,4000)]:
            l,t,r,b = rect_for_boxes([box],6000,4000,.2)
            self.assertTrue(0 <= l < r <= 1 and 0 <= t < b <= 1)
            self.assertLessEqual(l*6000, box[0]+.0001)
            self.assertGreaterEqual(r*6000, box[2]-.0001)
            self.assertLessEqual(t*4000, box[1]+.0001)
            self.assertGreaterEqual(b*4000, box[3]-.0001)
    def test_empty(self):
        with self.assertRaises(Skip): rect_for_boxes([],6000,4000)
    def test_tiles(self):
        self.assertEqual(positions(1280,1280,960), [0])
        self.assertEqual(positions(4096,1280,960)[-1],2816)
    def test_free_ratio(self):
        a = rect_for_boxes([(1000,1000,2500,1150)],6000,4000,.2,"free")
        self.assertGreater((a[2]-a[0])/(a[3]-a[1]),2)

class TestXMP(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.raw = self.root / "航展照片 001.ARW"
        self.raw.write_bytes(b"fake RAW bytes - never overwritten")
        self.xmp = self.raw.with_suffix(".xmp")
        self.xmp.write_bytes(XMP)
        self.db = open_db(self.root / "backup.db")
    def tearDown(self):
        self.db.close()
        self.temp.cleanup()
    def apply(self):
        return apply_one(self.db, self.raw, FakeDetector(), .20, "original", lambda:False)
    def restore(self):
        return restore_one(self.db,self.raw)
    def test_apply_restore_preserve_rating(self):
        self.apply()
        data = self.xmp.read_bytes()
        tree,desc,_ = parse_xmp(data)
        self.assertLess(float(snapshot(desc)["CropRight"])-float(snapshot(desc)["CropLeft"]),.3)
        desc.set(tag("http://ns.adobe.com/xap/1.0/","Rating"),"5")
        desc.set(tag(CRS,"Exposure2012"),"+1.25")
        self.xmp.write_bytes(etree.tostring(tree))
        self.restore()
        tree,desc,_ = parse_xmp(self.xmp.read_bytes())
        _,orig,_ = parse_xmp(XMP)
        self.assertEqual(snapshot(desc),snapshot(orig))
        self.assertEqual(desc.get(tag("http://ns.adobe.com/xap/1.0/","Rating")),"5")
        self.assertEqual(desc.get(tag(CRS,"Exposure2012")),"+1.25")
        self.assertIsNotNone(desc.find(tag(CRS,"ToneCurvePV2012")))
        self.assertEqual(self.raw.read_bytes(),b"fake RAW bytes - never overwritten")
        self.assertEqual(self.db.execute("select original_xmp from backups").fetchone()[0],XMP)
    def test_protect_manual_crop(self):
        self.apply()
        tree,desc,_ = parse_xmp(self.xmp.read_bytes())
        desc.set(tag(CRS,"CropLeft"),"0.11")
        self.xmp.write_bytes(etree.tostring(tree))
        before = self.xmp.read_bytes()
        with self.assertRaises(Skip): self.restore()
        self.assertEqual(self.xmp.read_bytes(),before)
        self.assertIsNotNone(active_backup(self.db,identity(self.raw)[0]))
    def test_missing_sidecar(self):
        self.xmp.unlink()
        with self.assertRaises(Skip): self.apply()
    def test_rotated(self):
        self.xmp.write_bytes(XMP.replace(b'tiff:Orientation="1"',b'tiff:Orientation="6"'))
        with self.assertRaises(Skip): self.apply()
    def test_acr(self):
        self.raw.with_suffix(".acr").write_bytes(b"dummy")
        with self.assertRaises(Skip): self.apply()
    def test_cancel_before_write(self):
        with self.assertRaises(InterruptedError):
            apply_one(self.db,self.raw,FakeDetector(),.2,"original",lambda:True)
        self.assertEqual(self.xmp.read_bytes(),XMP)
    def test_repeat_apply(self):
        self.apply()
        before=self.xmp.read_bytes()
        with self.assertRaises(Skip): self.apply()
        self.assertEqual(self.xmp.read_bytes(),before)
    def test_dry_scan(self):
        scan_one(self.raw,FakeDetector(),.2,"original",lambda:False)
        self.assertEqual(self.xmp.read_bytes(),XMP)
        self.assertEqual(self.db.execute("SELECT count(*) FROM backups").fetchone()[0],0)
    def test_conflict_rejected(self):
        with self.assertRaises(Skip):
            atomic_write(self.xmp,b"not XMP",expected=b"wrong")
        self.assertEqual(self.xmp.read_bytes(),XMP)
    def test_original_no_crop(self):
        before = XMP.replace(b'crs:HasCrop="True"',b'crs:HasCrop="False"')
        self.xmp.write_bytes(before)
        self.apply()
        self.restore()
        self.assertEqual(snapshot(parse_xmp(self.xmp.read_bytes())[1]),
                         snapshot(parse_xmp(before)[1]))
    def test_restore_retry_if_catalog_overwrites(self):
        self.apply()
        applied=self.xmp.read_bytes()
        self.restore()
        # Simulate accidental Ctrl+S before reading the restored XMP.
        self.xmp.write_bytes(applied)
        self.restore()
        self.assertEqual(snapshot(parse_xmp(self.xmp.read_bytes())[1]),
                         snapshot(parse_xmp(XMP)[1]))
    def test_apply_again_after_completed_restore(self):
        self.apply()
        self.restore()
        self.apply()
        self.assertEqual(self.db.execute("SELECT count(*) FROM backups").fetchone()[0],2)
    def test_changed_raw(self):
        self.apply()
        self.raw.write_bytes(b"new RAW identity")
        with self.assertRaises(Skip): self.restore()

if __name__ == "__main__":
    unittest.main()
