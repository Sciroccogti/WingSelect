import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
from PIL import Image
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from detector import aspect_matches, candidate_preview, embedded_preview, padded_sony_crop, metadata_crop
from crop_core import Skip

def jpeg(w,h):
    stream=io.BytesIO()
    Image.new("RGB",(w,h)).save(stream,"JPEG")
    return stream.getvalue()

def fake_raw(w,h):
    raw=Mock()
    raw.sizes=SimpleNamespace(flip=0,width=6000,height=4000)
    raw.extract_thumb.return_value=SimpleNamespace(format="JPEG",data=jpeg(w,h))
    raw.__enter__=Mock(return_value=raw)
    raw.__exit__=Mock(return_value=False)
    raw.postprocess.return_value=np.zeros((800,1200,3),dtype=np.uint8)
    module=SimpleNamespace(imread=Mock(return_value=raw),
                           ThumbFormat=SimpleNamespace(JPEG="JPEG"),
                           LibRawError=OSError,LibRawIOError=OSError)
    return raw,module

class PreviewTests(unittest.TestCase):
    def test_ratio(self):
        self.assertTrue(aspect_matches(1620,1080,6000,4000))
        self.assertFalse(aspect_matches(1920,1080,6000,4000))
    def test_candidate(self):
        notes=[]
        self.assertIsNone(candidate_preview(jpeg(640,360),6000,4000,"bad",notes))
        im=candidate_preview(jpeg(600,400),6000,4000,"good",notes)
        self.assertEqual(im.info["airshow_preview_source"],"good")
        self.assertIn("bad=640x360",notes)
    def test_keep_matching_embedded(self):
        raw,mod=fake_raw(600,400)
        with patch.dict(sys.modules,{"rawpy":mod}), patch("detector.alternate_previews") as alt:
            im=embedded_preview(Path("a.ARW"))
        self.assertEqual(im.size,(600,400))
        alt.assert_not_called();raw.postprocess.assert_not_called()
    def test_alternate_preview(self):
        raw,mod=fake_raw(640,360)
        alt_im=candidate_preview(jpeg(600,400),6000,4000,"PreviewImage",[])
        with patch.dict(sys.modules,{"rawpy":mod}), patch("detector.alternate_previews",return_value=alt_im):
            im=embedded_preview(Path("a.ARW"))
        self.assertEqual(im.info["airshow_preview_source"],"PreviewImage")
        raw.postprocess.assert_not_called()
    def test_opt_in_only(self):
        raw,mod=fake_raw(640,360)
        with tempfile.TemporaryDirectory() as t, patch.dict(sys.modules,{"rawpy":mod}), \
             patch("detector.alternate_previews",return_value=None), \
             patch("detector.RAW_FALLBACK_FLAG",Path(t)/"flag"):
            with self.assertRaisesRegex(Skip,"RAW=6000x4000.*LibRaw JPEG=640x360"):
                embedded_preview(Path("a.ARW"))
            raw.postprocess.assert_not_called()
            (Path(t)/"flag").touch()
            im=embedded_preview(Path("a.ARW"))
            self.assertEqual(im.info["airshow_preview_source"],"half-size RAW render")
            raw.postprocess.assert_called_once_with(half_size=True,user_flip=0,use_camera_wb=True,output_bps=8)
    def test_not_force_aspect(self):
        raw,mod=fake_raw(640,360)
        raw.postprocess.return_value=np.zeros((720,1280,3),dtype=np.uint8)
        with tempfile.TemporaryDirectory() as t, patch.dict(sys.modules,{"rawpy":mod}), \
             patch("detector.alternate_previews",return_value=None), \
             patch("detector.RAW_FALLBACK_FLAG",Path(t)/"flag"):
            (Path(t)/"flag").touch()
            with self.assertRaisesRegex(Skip,"half RAW=1280x720"):
                embedded_preview(Path("a.ARW"))
    def test_sony_tile_grid_exact_user_case(self):
        raw,mod=fake_raw(7008,4672)
        raw.sizes=SimpleNamespace(flip=0,width=7168,height=5120,crop_width=7008,crop_height=4672)
        with patch.dict(sys.modules,{"rawpy":mod}), patch("detector.alternate_previews") as alt, patch("detector.metadata_crop") as meta:
            im=embedded_preview(Path("a.ARW"))
        self.assertEqual(im.size,(7008,4672))
        self.assertIn("effective crop 7008x4672",im.info["airshow_preview_source"])
        alt.assert_not_called();meta.assert_not_called();raw.postprocess.assert_not_called()
    def test_sony_exif_crop(self):
        raw,mod=fake_raw(7008,4672)
        raw.sizes=SimpleNamespace(flip=0,width=7168,height=5120)
        with patch.dict(sys.modules,{"rawpy":mod}), patch("detector.metadata_crop",return_value=(7008,4672)), patch("detector.alternate_previews") as alt:
            im=embedded_preview(Path("a.ARW"))
        self.assertEqual(im.size,(7008,4672))
        alt.assert_not_called();raw.postprocess.assert_not_called()
    def test_metadata_read_and_conflict(self):
        import json
        good=[{"SubIFD:SonyCropSize":"7008 4672","SubIFD:DefaultCropSize":"7008 4672"}]
        with patch("focus.exiftool_path",return_value="exiftool"), patch("subprocess.run") as run:
            run.return_value=SimpleNamespace(stdout=json.dumps(good).encode())
            self.assertEqual(metadata_crop(Path("a.ARW"),7168,5120,[]),(7008,4672))
            good[0]["SubIFD:DefaultCropSize"]="7008 4000"
            run.return_value=SimpleNamespace(stdout=json.dumps(good).encode())
            self.assertIsNone(metadata_crop(Path("a.ARW"),7168,5120,[]))
    def test_reject_large_crop_and_non_tile(self):
        self.assertTrue(padded_sony_crop(7168,5120,7008,4672))
        self.assertFalse(padded_sony_crop(7168,5120,7008,3942))
        self.assertFalse(padded_sony_crop(7168,5120,4672,3114))
        self.assertFalse(padded_sony_crop(6000,4000,5900,3900))
        self.assertFalse(padded_sony_crop(7168,5120,7200,4672))
    def test_no_crop_evidence_still_skip(self):
        raw,mod=fake_raw(7008,4672)
        raw.sizes=SimpleNamespace(flip=0,width=7168,height=5120)
        with tempfile.TemporaryDirectory() as t, patch.dict(sys.modules,{"rawpy":mod}), patch("detector.alternate_previews",return_value=None), patch("detector.metadata_crop",return_value=None), patch("detector.RAW_FALLBACK_FLAG",Path(t)/"flag"):
            with self.assertRaisesRegex(Skip,"RAW=7168x5120"):
                embedded_preview(Path("a.ARW"))
        raw.postprocess.assert_not_called()
if __name__=="__main__": unittest.main()
