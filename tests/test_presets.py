"""Tests for independent subject filtering, target policy and v1/v2 job protocol."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from detector import class_ids, select_targets, Detector
from crop_core import rect_for_boxes
from main import manifest, run_job

class SubjectTests(unittest.TestCase):
    def test_coco_filtering(self):
        classes = {0:"person", 4:"airplane", 14:"bird", 15:"cat"}
        self.assertEqual(class_ids(classes,"airplane"),[4])
        self.assertEqual(class_ids(classes,"bird"),[14])
        self.assertEqual(class_ids(["dog","bird","airplane"],"bird"),[1])
        self.assertEqual(class_ids({1:"aircraft",2:"AIRPLANE",3:"bird"},"airplane"),[1,2])
        with self.assertRaises(RuntimeError): class_ids({0:"person"},"bird")
        with self.assertRaises(ValueError): class_ids(classes,"car")

    def test_formation_vs_single_bird(self):
        boxes = [(100,100,400,350,.85),(800,200,900,300,.96)]
        all_boxes = select_targets(boxes,1000,800,"all")
        largest = select_targets(boxes,1000,800,"largest")
        self.assertEqual(len(all_boxes), 2)
        self.assertEqual(largest, [(100,100,400,350)])
        wider = rect_for_boxes(all_boxes,1000,800,.20)
        tighter = rect_for_boxes(largest,1000,800,.15)
        self.assertGreater(wider[2]-wider[0], tighter[2]-tighter[0])
        self.assertGreaterEqual(wider[2]*1000, 900)
        self.assertLess(tighter[2]*1000, 800)

    def test_target_clipping_and_invalids(self):
        boxes = [(-20,-30,120,150,.9), (990,780,1030,850,.8),
                 (100,100,99,100,.99), (float("nan"),0,100,100,.99)]
        self.assertEqual(select_targets(boxes,1000,800,"all"),
                         [(0.,0.,120,150),(990,780,1000.,800.)])
        self.assertEqual(select_targets(boxes,1000,800,"largest"),[(0.,0.,120,150)])
        self.assertEqual(select_targets([],1000,800,"largest"),[])
        with self.assertRaises(ValueError):
            select_targets(boxes,1000,800,"unknown")

    def test_equal_area_prefers_confidence(self):
        a=(0,0,50,50,.1)
        b=(90,90,140,140,.7)
        self.assertEqual(select_targets([a,b],200,200,"largest"),[b[:4]])

    def _detector(self, mode, policy, results):
        detector = Detector.__new__(Detector)
        detector.mode = mode
        detector.targets = policy
        detector.predict = Mock(side_effect=results)
        return detector

    def test_thorough_tile_mapping(self):
        # 1920x1280 image -> full image and tiles at x=0 and x=640.
        detector = self._detector("thorough","all",[
            [(10,10,100,100,.8)], [], [(1000,100,1100,200,.7)]
        ])
        with patch("detector.embedded_preview",return_value=Image.new("RGB",(1920,1280))):
            w,h,boxes=detector.detect(Path("test.ARW"))
        self.assertEqual((w,h),(1920,1280))
        self.assertEqual(boxes,[(10,10,100,100),(1640,100,1740,200)])
        self.assertEqual(detector.predict.call_count,3)

    def test_balanced_skips_tiles_when_found(self):
        detector = self._detector("balanced","largest", [[(1,1,100,100,.8)]])
        with patch("detector.embedded_preview",return_value=Image.new("RGB",(1920,1280))):
            _,_,boxes=detector.detect(Path("test.ARW"))
        self.assertEqual(boxes,[(1,1,100,100)])
        self.assertEqual(detector.predict.call_count,1)

class ManifestTests(unittest.TestCase):
    def test_v2_parameters(self):
        with tempfile.TemporaryDirectory() as t:
            job=Path(t)
            p=job/"小鸟.ARW"
            (job/"manifest.txt").write_text("\n".join([
                "AIRSHOWSELECT2","scan","0.15","0.2","thorough","original",
                "auto","bird","largest",str(p)
            ]),encoding="utf-8")
            self.assertEqual(manifest(job),
                ("scan",.15,.2,"thorough","original","auto","bird","largest",[p]))

    def test_v1_compatibility(self):
        with tempfile.TemporaryDirectory() as t:
            job=Path(t)
            p=job/"aircraft.ARW"
            (job/"manifest.txt").write_text("\n".join([
                "apply",".2",".25","balanced","original","auto",str(p)
            ]))
            self.assertEqual(manifest(job),
                ("apply",.2,.25,"balanced","original","auto","airplane","all",[p]))

    def test_invalid_subject(self):
        with tempfile.TemporaryDirectory() as t:
            job=Path(t)
            (job/"manifest.txt").write_text("\n".join([
                "AIRSHOWSELECT2","scan",".15",".2","thorough","original",
                "auto","bad","largest","test.ARW"
            ]))
            with self.assertRaises(ValueError): manifest(job)

    def test_bird_scan_dispatch(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            job=root/"job"; job.mkdir()
            raw=root/"鸟.ARW"; raw.write_bytes(b"sample")
            (job/"manifest.txt").write_text("\n".join([
                "AIRSHOWSELECT2","scan",".15",".2","thorough","original","auto",
                "bird","largest",str(raw)
            ]),encoding="utf-8")
            fake = Mock()
            fake.description = "test GPU"
            fake.detect.return_value = (1000,800,[(100,100,400,300)])
            with patch("main.STATE",root/"state"), patch("detector.Detector",return_value=fake) as ctor:
                self.assertEqual(run_job(job),0)
            args=ctor.call_args.args
            self.assertEqual(args[1:],(.2,"thorough","auto","bird","largest"))
            self.assertIn("Subject: bird",(job/"summary.txt").read_text())
            self.assertIn("Targets: largest",(job/"summary.txt").read_text())
            self.assertEqual(raw.read_bytes(),b"sample")
            self.assertFalse(raw.with_suffix(".xmp").exists())

if __name__ == "__main__":
    unittest.main()
