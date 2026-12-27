"""Synthetic TIFF/ARW directory fixtures; no copyrighted/user photos included."""
import io
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from arw_preview import Reader,read_layout,direct_preview,LayoutError
from detector import embedded_preview,candidate_preview
from crop_core import Skip

def jpeg(w,h):
    s=io.BytesIO()
    Image.new("RGB",(w,h),(110,140,180)).save(s,"JPEG")
    return s.getvalue()

def fixture(path,*,endian="<",orientation=1,conflict=False,
            crop=(600,400),preview=(600,400),bad_crop=False,truncated=False,
            cycle=False,wrong_large=False):
    """Standard TIFF IFD chain with independent RAW storage/crop and JPEG ranges."""
    e=endian
    pack=lambda fmt,*v:struct.pack(e+fmt,*v)
    chunks=bytearray(4096)
    chunks[:8]=(b"II" if e=="<" else b"MM")+pack("HI",42,8)
    prefix=1500
    def add(data):
        nonlocal prefix
        loc=prefix
        chunks[loc:loc+len(data)]=data
        prefix+=len(data)
        return loc
    def make_ifd(off,fields,next_ifd=0):
        fields=sorted(fields)
        buf=bytearray(pack("H",len(fields)))
        for tag,typ,value in fields:
            if typ==2: raw=value;count=len(raw)
            else:
                fmt={3:"H",4:"I"}[typ]
                raw=pack(str(len(value))+fmt,*value);count=len(value)
            slot=raw.ljust(4,b"\0") if len(raw)<=4 else pack("I",add(raw))
            buf.extend(pack("HHI",tag,typ,count)+slot)
        buf.extend(pack("I",next_ifd))
        chunks[off:off+len(buf)]=buf
    def append_data(data):
        off=len(chunks); chunks.extend(data); return off,len(data)
    small=append_data(jpeg(480,320))
    large=append_data(jpeg(*preview))
    wrong=append_data(jpeg(1280,720)) if wrong_large else None
    raw_start,raw_n=append_data(b"x"*32)
    make_ifd(8,[(254,4,(1,)),(259,3,(6,)),(271,2,b"SONY\0"),(272,2,b"ILCE-7M5\0"),
                (274,3,(orientation,)),(330,4,(400,)),(513,4,(small[0],)),(514,4,(small[1],))],800)
    make_ifd(400,[(254,4,(0,)),(256,4,(640,)),(257,4,(416,)),(259,3,(32766,)),(262,3,(32803,)),
                    (273,4,(raw_start,)),(279,4,(raw_n+20 if truncated else raw_n,)),
                    (50719,4,(50 if bad_crop else 12,8)),(50720,4,crop),
                    (0x74c7,4,(50 if bad_crop else 12,8)),(0x74c8,4,(600,390) if conflict else crop)])
    make_ifd(800,[(254,4,(1,)),(259,3,(7,)),(274,3,(orientation,)),(513,4,(large[0],)),(514,4,(large[1],))],8 if cycle else 1100 if wrong else 0)
    if wrong:
        make_ifd(1100,[(254,4,(1,)),(259,3,(7,)),(513,4,(wrong[0],)),(514,4,(wrong[1],))])
    path.write_bytes(chunks)

class DirectTests(unittest.TestCase):
    def test_both_endiannesses_and_largest(self):
        for endian in ("<",">"):
            with tempfile.TemporaryDirectory() as t:
                p=Path(t)/"中文.ARW"
                fixture(p,endian=endian,wrong_large=True)
                before=p.read_bytes()
                # No rawpy installed/available; direct path must still work.
                with patch.dict(sys.modules,{"rawpy":None}):
                    with embedded_preview(p) as im:
                        self.assertEqual(im.size,(600,400))
                        self.assertIn("no LibRaw",im.info["airshow_preview_source"])
                self.assertEqual(p.read_bytes(),before)
    def test_explicit_geometry(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"a.ARW";fixture(p)
            with p.open("rb") as f:
                layout=read_layout(Reader(f))
            self.assertEqual((layout.storage,layout.crop,layout.origin,layout.compression),
                             ((640,416),(600,400),(12,8),32766))
    def test_mismatching_high_res_preview_uses_smaller(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"a.ARW";fixture(p,preview=(640,360))
            im,layout=direct_preview(p,candidate_preview,[])
            self.assertEqual(im.size,(480,320));im.close()
    def test_invalid_metadata_no_direct_preview(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"a.ARW"
            for options in (dict(conflict=True),dict(bad_crop=True),dict(truncated=True),dict(cycle=True)):
                fixture(p,**options)
                notes=[]
                im,layout=direct_preview(p,candidate_preview,notes)
                self.assertIsNone(im);self.assertIsNone(layout)
                self.assertTrue(notes)
    def test_rotated_skip_even_if_rawpy_would_work(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"a.ARW";fixture(p,orientation=6)
            with self.assertRaisesRegex(Skip,"Rotated"):
                embedded_preview(p)
    def test_rawpy_unsupported_report(self):
        class RawError(Exception): pass
        class Unsupported(RawError): pass
        mod=SimpleNamespace(imread=Mock(side_effect=Unsupported("Unsupported file format")),LibRawError=RawError,LibRawIOError=OSError)
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"a.ARW";p.write_bytes(b"bad")
            with patch.dict(sys.modules,{"rawpy":mod}):
                with self.assertRaisesRegex(Skip,"No verified preview.*LibRaw open failed"):
                    embedded_preview(p)
    def test_unsupported_open_exiftool_independent_fallback(self):
        class RawError(Exception): pass
        mod=SimpleNamespace(imread=Mock(side_effect=RawError("Unsupported")),LibRawError=RawError,LibRawIOError=OSError)
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"a.ARW";fixture(p)
            # Emulate a valid layout without a usable direct JPEG.
            with p.open("rb") as f: layout=read_layout(Reader(f))
            verified=Image.new("RGB",(600,400))
            with patch.dict(sys.modules,{"rawpy":mod}),patch("arw_preview.direct_preview",return_value=(None,layout)),patch("detector.alternate_previews",return_value=verified) as alternate:
                self.assertIs(embedded_preview(p),verified)
                self.assertEqual(alternate.call_args.args[:3],(p,600,400))
            verified.close()

if __name__=="__main__": unittest.main()
