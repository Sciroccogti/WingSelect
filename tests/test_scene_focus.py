import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from scene import decide_scene,FlightOnlyDetector
from focus import focus_point,point_in_polygon,FocusMatcher,run_focus_job
from crop_core import Skip
from main import manifest,run_job

class SceneTests(unittest.TestCase):
    def test_conservative_classes(self):
        self.assertEqual(decide_scene(dict(flight=.8,indoor=.05,ground=.1,other=.05)),"flight")
        self.assertEqual(decide_scene(dict(flight=.04,indoor=.85,ground=.04,other=.07)),"indoor")
        self.assertEqual(decide_scene(dict(flight=.04,indoor=.04,ground=.85,other=.07)),"ground")
        self.assertEqual(decide_scene(dict(flight=.52,indoor=.4,ground=.04,other=.04)),"unknown")
        self.assertEqual(decide_scene(dict(flight=.03,indoor=.03,ground=.04,other=.9)),"unknown")
    def test_never_detect_indoor(self):
        d=Mock();d.description="test";c=Mock()
        c.classify.return_value=("indoor",dict(flight=.05,indoor=.85,ground=.05,other=.05))
        wrapper=FlightOnlyDetector(d,c)
        with patch("detector.embedded_preview",return_value=Image.new("RGB",(800,600))):
            with self.assertRaises(Skip): wrapper.detect(Path("test.ARW"),lambda:False)
        d.detect_image.assert_not_called()
    def test_flight_passes(self):
        d=Mock();d.description="test";c=Mock()
        c.classify.return_value=("flight",dict(flight=.9,indoor=.03,ground=.04,other=.03))
        d.detect_image.return_value=(800,600,[(100,100,200,200)])
        wrapper=FlightOnlyDetector(d,c)
        with patch("detector.embedded_preview",return_value=Image.new("RGB",(800,600))):
            self.assertEqual(wrapper.detect(Path("test.ARW"),lambda:False),d.detect_image.return_value)
        d.detect_image.assert_called_once()
    def test_manifest_v3(self):
        with tempfile.TemporaryDirectory() as t:
            job=Path(t)
            (job/"manifest.txt").write_text("AIRSHOWSELECT3\napply\n0.2\n0.25\nbalanced\noriginal\nauto\nairplane\nall\nflight\nA.ARW\n")
            self.assertEqual(manifest(job,extended=True)[-2],"flight")
    def test_user_scene_presets(self):
        scores=dict(flight=.600,indoor=.019,ground=.007,other=.374)
        self.assertEqual(decide_scene(scores,.65,.15),"unknown")
        self.assertEqual(decide_scene(scores,.55,.10),"flight")
        self.assertEqual(decide_scene(scores,.45,.05),"flight")
        self.assertEqual(decide_scene(scores,.55,.25),"unknown")
        # A non-flight winner is never accepted, even with low thresholds.
        self.assertNotEqual(decide_scene(dict(flight=.40,indoor=.41,ground=.1,other=.09),.25,0),"flight")
        self.assertEqual(decide_scene(dict(flight=.5,indoor=.5,ground=0,other=0),.25,0),"unknown")
    def test_v4_manifest_and_dispatch(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);job=root/"job";job.mkdir()
            raw=root/"a.ARW";raw.write_bytes(b"raw")
            path=job/"manifest.txt"
            path.write_text("\n".join(["AIRSHOWSELECT4","scan",".2",".25","balanced","original","auto","airplane","all","flight",".55",".10",str(raw)]))
            self.assertEqual(manifest(job,extended=True,with_thresholds=True)[-4:],("flight",.55,.10,[raw]))
            d=Mock();d.description="test";d.detect_image.return_value=(800,600,[(100,100,200,200)])
            c=Mock();c.classify.return_value=("unknown",dict(flight=.600,indoor=.019,ground=.007,other=.374))
            with patch("main.STATE",root/"state"),patch("detector.Detector",return_value=d),patch("scene.SceneClassifier",return_value=c),patch("detector.embedded_preview",return_value=Image.new("RGB",(800,600))):
                self.assertEqual(run_job(job),0)
            self.assertIn("Success: 1",(job/"summary.txt").read_text())
            self.assertIn("minimum=0.550",(job/"report.tsv").read_text(encoding="utf-8-sig"))
            self.assertIn("required gap=0.100",(job/"report.tsv").read_text(encoding="utf-8-sig"))
            self.assertFalse(raw.with_suffix(".xmp").exists())
            for bad in ("nan","1.01",".24"):
                path.write_text("\n".join(["AIRSHOWSELECT4","scan",".2",".25","balanced","original","auto","airplane","all","flight",bad,".10",str(raw)]))
                with self.assertRaises(ValueError): manifest(job,extended=True,with_thresholds=True)
    def test_legacy_thresholds(self):
        with tempfile.TemporaryDirectory() as t:
            job=Path(t)
            (job/"manifest.txt").write_text("AIRSHOWSELECT3\napply\n0.2\n0.25\nbalanced\noriginal\nauto\nairplane\nall\nflight\nA.ARW\n")
            self.assertEqual(manifest(job,extended=True,with_thresholds=True)[-3:-1],(.65,.15))
    def test_gap_enforced_in_wrapper(self):
        d=Mock();d.description="test";c=Mock()
        c.classify.return_value=("flight",dict(flight=.600,indoor=.019,ground=.007,other=.374))
        wrapper=FlightOnlyDetector(d,c,.55,.25)
        with patch("detector.embedded_preview",return_value=Image.new("RGB",(800,600))):
            with self.assertRaisesRegex(Skip,"flight lead=0.226; minimum=0.550; required gap=0.250"):
                wrapper.detect(Path("test.ARW"),lambda:False)
        d.detect_image.assert_not_called()
class FocusTests(unittest.TestCase):
    def test_coordinate_transform(self):
        x,y,f=focus_point({"Sony:FocusLocation":"6000 4000 4500 2000","Sony:FocusFrameSize":"100 80"},3000,2000)
        self.assertEqual((x,y,f),(2250.,1000.,(50.,40.)))
    def test_central_fallback(self):
        with self.assertRaises(Skip): focus_point({"Sony:FocusLocation":"6000 4000 3000 2000"},3000,2000)
        self.assertEqual(focus_point({"Sony:FocusLocation":"6000 4000 3000 2000","Sony:FocusFrameSize":"100 100"},3000,2000)[:2],(1500.,1000.))
    def test_missing_wrong_manual(self):
        for m in ({},{"Sony:FocusLocation":"6000 4000 100 200","Sony:FocusMode":"Manual Focus"},
                 {"Sony:FocusLocation":"6000 4000 6250 200"},{"Sony:FocusLocation":"6000 3000 100 200"}):
            with self.assertRaises(Skip): focus_point(m,3000,2000)
    def test_polygon_not_bbox(self):
        poly=[(0,0),(100,0),(0,100)]
        self.assertTrue(point_in_polygon(poly,20,20))
        self.assertFalse(point_in_polygon(poly,90,90))
        self.assertTrue(point_in_polygon(poly,50,50))
    def test_global_hit(self):
        m=FocusMatcher.__new__(FocusMatcher)
        m.masks=Mock(return_value=[[(100,100),(300,100),(300,300),(100,300)]])
        meta={"Sony:FocusLocation":"900 600 200 200"}
        with patch("focus.embedded_preview",return_value=Image.new("RGB",(900,600))):
            self.assertEqual(m.match(Path("a.ARW"),meta,lambda:False)[0],"hit")
    def test_global_miss_and_unknown(self):
        m=FocusMatcher.__new__(FocusMatcher)
        meta={"Sony:FocusLocation":"900 600 200 200"}
        with patch("focus.embedded_preview",return_value=Image.new("RGB",(900,600))):
            m.masks=Mock(return_value=[[(400,100),(500,100),(500,300),(400,300)]])
            self.assertEqual(m.match(Path("a.ARW"),meta,lambda:False)[0],"miss")
            m.masks=Mock(return_value=[])
            self.assertEqual(m.match(Path("a.ARW"),meta,lambda:False)[0],"unknown")
    def test_focus_tile(self):
        m=FocusMatcher.__new__(FocusMatcher)
        m.masks=Mock(side_effect=[[],[[(600,550),(700,550),(700,650),(600,650)]]])
        meta={"Sony:FocusLocation":"2400 1200 1500 600"}
        with patch("focus.embedded_preview",return_value=Image.new("RGB",(2400,1200))):
            self.assertEqual(m.match(Path("a.ARW"),meta,lambda:False)[0],"hit")
    def test_read_only_dispatch(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);job=root/"job";job.mkdir();raw=root/"鸟.ARW";raw.write_bytes(b"raw")
            m=Mock();m.description="test";m.match.return_value=("hit","test")
            with patch("focus.exiftool_path",return_value="exiftool"),patch("focus.FocusMatcher",return_value=m),patch("focus.read_metadata",return_value={}):
                run_focus_job(root,job,[raw],.2,"cpu","bird",lambda:False)
            self.assertEqual((job/"hits.txt").read_text(),"1\n")
            self.assertEqual(raw.read_bytes(),b"raw")
            self.assertFalse(raw.with_suffix(".xmp").exists())
if __name__=="__main__": unittest.main()
