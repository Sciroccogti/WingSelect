import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from burst import (Options,Photo,Features,parse_manifest,capture_time,camera_stream,
                   features,image_sharpness,similarity,distinct_boxes,duplicate_candidate,
                   burst_groups,recommend,run_burst_job,normalized_path,MAX_GROUP)
from crop_core import Skip
from main import run_job

def opts(**overrides):
    values=dict(subject="airplane",device="cpu",mode="fast",confidence=.25,
                gap=1.,group_similarity=.70,duplicate_similarity=.94,top_n=1)
    values.update(overrides)
    return Options(**values)

def sample():
    im=Image.new("RGB",(320,240),(120,175,220))
    d=ImageDraw.Draw(im)
    d.polygon([(75,120),(125,114),(143,60),(160,60),(158,115),(229,118),
               (246,122),(229,127),(158,130),(160,182),(143,182),(125,131),(75,126)],fill=(30,44,55))
    d.line([(100,121),(218,121)],fill=(200,200,190),width=3)
    return im

def make_photo(index,t,feat,stream=("A","serial:1")):
    return Photo(index,Path(f"DSC{index:05d}.ARW"),time=t,timestamp="date",precise=True,
                 stream=stream,feature=feat)

def clone_feat(f,**kwargs):
    values=dict(f.__dict__);values.update(kwargs)
    return Features(**values)

class MetadataTests(unittest.TestCase):
    def test_capture_subseconds(self):
        a,stamp,precise=capture_time({"ExifIFD:DateTimeOriginal":"2026:12:20 12:00:00","ExifIFD:SubSecTimeOriginal":"005"})
        b,_,_=capture_time({"Composite:SubSecDateTimeOriginal":"2026:12:20 12:00:00.105-08:00"})
        self.assertAlmostEqual(b-a,.1,places=5)
        self.assertTrue(precise);self.assertTrue(stamp.endswith(".005"))
    def test_missing_invalid_capture(self):
        for data in ({},{"ExifIFD:DateTimeOriginal":"0000:00:00 00:00:00"},{"File:FileModifyDate":"2026:12:20 12:00:00"}):
            self.assertIsNone(capture_time(data)[0])
        _,_,precise=capture_time({"ExifIFD:DateTimeOriginal":"2026:12:20 12:00:00"})
        self.assertFalse(precise)
    def test_camera_streams(self):
        a={"IFD0:Model":"A","Sony:SerialNumber":"123"}
        b={"IFD0:Model":"A","Sony:SerialNumber":"124"}
        self.assertNotEqual(camera_stream(a,Path("one/a.ARW")),camera_stream(b,Path("one/b.ARW")))
        self.assertEqual(camera_stream(a,Path("one/a.ARW")),camera_stream(a,Path("two/b.ARW")))
        self.assertNotEqual(camera_stream({"IFD0:Model":"A"},Path("one/a.ARW")),camera_stream({"IFD0:Model":"A"},Path("two/b.ARW")))
        self.assertIsNone(camera_stream({},Path("a.ARW")))
    def test_manifest(self):
        with tempfile.TemporaryDirectory() as t:
            job=Path(t)
            data=["AIRSHOWBURST1","bird","auto","balanced",".2",".7",".70",".94","3","1","鸟.ARW"]
            (job/"manifest.txt").write_text("\n".join(data))
            o,paths=parse_manifest(job)
            self.assertEqual((o.subject,o.top_n,o.gap,paths),("bird",3,.7,[Path("鸟.ARW")]))
            for key,value in [(5,"nan"),(6,".96"),(7,".69"),(8,"2.5"),(9,"x")]:
                malformed=data[:];malformed[key]=value
                (job/"manifest.txt").write_text("\n".join(malformed))
                with self.assertRaises(ValueError): parse_manifest(job)

class FeatureTests(unittest.TestCase):
    def test_sharpness_blur_and_similarity(self):
        im=sample()
        blur=im.filter(ImageFilter.GaussianBlur(2.3))
        a=features(im,[(70,55,250,190)])
        b=features(blur,[(70,55,250,190)])
        self.assertGreater(a.sharpness,b.sharpness)
        self.assertGreater(similarity(a,b),.94)
        self.assertIsNotNone(duplicate_candidate(a,b,.94))
    def test_uniform_and_small_review(self):
        with self.assertRaises(Skip): features(Image.new("RGB",(320,240)),[(10,10,200,200)])
        with self.assertRaises(Skip): features(sample(),[(10,10,20,20)])
        with self.assertRaises(Skip): features(sample(),[])
    def test_overlapping_tile_boxes(self):
        boxes=distinct_boxes([(10,10,80,80),(12,12,80,79),(90,90,120,120)],200,200)
        self.assertEqual(len(boxes),2)
    def test_distinct_geometry(self):
        a=features(sample(),[(70,55,250,190)])
        self.assertIsNone(duplicate_candidate(a,clone_feat(a,count=2),.94))
        self.assertIsNone(duplicate_candidate(a,clone_feat(a,bbox=(.80,.5,.3,.3)),.94))
        self.assertIsNone(duplicate_candidate(a,clone_feat(a,gray=-a.gray),.94))

class GroupTests(unittest.TestCase):
    def setUp(self):
        self.f=features(sample(),[(70,55,250,190)])
    def test_burst_separation_and_unknown(self):
        a=make_photo(1,10,self.f)
        b=make_photo(2,10.2,self.f)
        c=make_photo(3,12,self.f)
        d=make_photo(4,10.1,self.f,("A","serial:2"))
        e=make_photo(5,None,self.f)
        g=burst_groups([b,e,c,d,a],opts())
        self.assertEqual([[p.index for p in group] for group in g],[[1,2],[4],[3]])
        self.assertEqual(e.status,"review")
    def test_time_and_visual_group_gate(self):
        a=make_photo(1,10,self.f)
        opposite=clone_feat(self.f,gray=-self.f.gray)
        b=make_photo(2,10.1,opposite)
        self.assertEqual(len(burst_groups([a,b],opts())),2)
    def test_cap(self):
        p=[make_photo(i,i*.01,self.f) for i in range(1,MAX_GROUP+3)]
        self.assertEqual([len(g) for g in burst_groups(p,opts())],[MAX_GROUP,2])
    def test_best_representative_and_alternates(self):
        a=make_photo(1,10,clone_feat(self.f,sharpness=8))
        b=make_photo(2,10.1,clone_feat(self.f,sharpness=12))
        c=make_photo(3,10.2,clone_feat(self.f,count=2,sharpness=10))
        g=recommend([a,b,c],opts())
        self.assertEqual(len(g),1)
        self.assertEqual((a.status,a.duplicate_of,b.status,c.status),("duplicate",2,"recommended","alternate"))
        self.assertEqual(b.score,100)
        a,b,c=[make_photo(i,10+i*.1,clone_feat(self.f,sharpness=20-i,count=i)) for i in (1,2,3)]
        recommend([a,b,c],opts(top_n=2))
        self.assertEqual((a.status,b.status,c.status),("recommended","recommended","alternate"))
    def test_no_duplicate_chaining(self):
        # A~B and B~C but A is different from C: C must stay distinct.
        a,b,c=[make_photo(i,10+i*.1,clone_feat(self.f,sharpness=20-i)) for i in (1,2,3)]
        with patch("burst.duplicate_candidate",side_effect=lambda x,y,th: .98 if {x.sharpness,y.sharpness} in ({19,18},{18,17}) else None):
            recommend([a,b,c],opts(top_n=2))
        self.assertEqual((a.status,b.status,c.status),("recommended","duplicate","recommended"))

class JobTests(unittest.TestCase):
    def setup_job(self,root):
        job=root/"job";job.mkdir()
        paths=[root/f"测试{i}.ARW" for i in range(3)]
        for p in paths:
            p.write_bytes(b"raw")
            p.with_suffix(".xmp").write_bytes(b"xmp")
        meta={normalized_path(p):{"IFD0:Model":"A","Sony:SerialNumber":"1",
              "ExifIFD:DateTimeOriginal":"2026:12:20 12:00:00","ExifIFD:SubSecTimeOriginal":str(i*100)} for i,p in enumerate(paths)}
        return job,paths,meta
    def test_job_dispatch_and_readonly(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);job,paths,meta=self.setup_job(root)
            (job/"manifest.txt").write_text("\n".join(["AIRSHOWBURST1","airplane","cpu","fast",".25","1",".70",".94","1","1"]+list(map(str,paths))),encoding="utf-8")
            d=Mock();d.description="test";d.detect_image.return_value=(320,240,[(70,55,250,190)])
            ims=[sample().filter(ImageFilter.GaussianBlur(2)),sample(),sample()]
            with patch("main.ROOT",root),patch("main.STATE",root/"state"),patch("burst.exiftool_path",return_value="exiftool"),patch("burst.read_metadata",return_value=meta),patch("burst.Detector",return_value=d),patch("burst.embedded_preview",side_effect=ims):
                self.assertEqual(run_job(job),0)
            self.assertEqual((job/"recommended.txt").read_text(),"2\n")
            self.assertEqual((job/"duplicate.txt").read_text(),"1\n3\n")
            self.assertEqual(len((job/"groups.txt").read_text().splitlines()),3)
            with (job/"report.tsv").open(encoding="utf-8-sig",newline="") as f:
                rows=list(csv.DictReader(f,delimiter="\t"))
            self.assertEqual(len(rows),3)
            self.assertEqual(rows[0]["duplicate_of_index"],"2")
            for p in paths:
                self.assertEqual(p.read_bytes(),b"raw")
                self.assertEqual(p.with_suffix(".xmp").read_bytes(),b"xmp")
    def test_unknown_and_cancel(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);job,paths,meta=self.setup_job(root)
            d=Mock();d.description="test";d.detect_image.return_value=(320,240,[])
            with patch("burst.exiftool_path",return_value="exiftool"),patch("burst.read_metadata",return_value=meta),patch("burst.Detector",return_value=d),patch("burst.embedded_preview",side_effect=lambda p:sample()):
                self.assertEqual(run_burst_job(root,job,paths,opts(),lambda:False),0)
            self.assertEqual((job/"review.txt").read_text(),"1\n2\n3\n")
            self.assertFalse((job/"recommended.txt").read_text())
            with patch("burst.exiftool_path",return_value="exiftool"),patch("burst.Detector",return_value=d):
                self.assertEqual(run_burst_job(root,job,paths,opts(),lambda:True),0)
            self.assertIn("Canceled",(job/"summary.txt").read_text())
            self.assertEqual((job/"review.txt").read_text(),"1\n2\n3\n")
            self.assertFalse((job/"groups.txt").read_text())
    def test_metadata_batch_failure_to_review(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);job,paths,_=self.setup_job(root)
            d=Mock();d.description="test"
            with patch("burst.exiftool_path",return_value="exiftool"),patch("burst.read_metadata",side_effect=RuntimeError("failed")),patch("burst.Detector",return_value=d):
                self.assertEqual(run_burst_job(root,job,paths,opts(),lambda:False),0)
            self.assertEqual((job/"review.txt").read_text(),"1\n2\n3\n")
            d.detect_image.assert_not_called()

if __name__=="__main__": unittest.main()
