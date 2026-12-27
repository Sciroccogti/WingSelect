"""Bounded, read-only Sony ARW TIFF directory/embedded JPEG reader.

No raw pixel decoding and no search through arbitrary file contents. Only accept
JPEGs explicitly referenced by reduced-image TIFF IFDs, using independent
RAW crop metadata to establish the coordinate geometry.
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path

from crop_core import Skip

class LayoutError(ValueError):
    pass

# Classic TIFF tags, plus the Sony ARW SubIFD crop tags.
WIDTH, HEIGHT, COMPRESSION, PHOTOMETRIC = 256, 257, 259, 262
MAKE, MODEL, ORIENTATION, SUBFILE = 271, 272, 274, 254
STRIP_OFFSETS, STRIP_COUNTS = 273, 279
TILE_OFFSETS, TILE_COUNTS = 324, 325
SUBIFDS, JPEG_OFFSET, JPEG_LENGTH = 330, 513, 514
DEFAULT_ORIGIN, DEFAULT_SIZE = 50719, 50720
SONY_ORIGIN, SONY_SIZE = 0x74c7, 0x74c8
WANTED = {WIDTH, HEIGHT, COMPRESSION, PHOTOMETRIC, MAKE, MODEL, ORIENTATION,
          SUBFILE, STRIP_OFFSETS, STRIP_COUNTS, TILE_OFFSETS, TILE_COUNTS,
          SUBIFDS, JPEG_OFFSET, JPEG_LENGTH, DEFAULT_ORIGIN, DEFAULT_SIZE,
          SONY_ORIGIN, SONY_SIZE}

MAX_IFDS = 48
MAX_ENTRIES = 1024
MAX_VALUES = 65536
MAX_JPEG = 64*1024*1024
MAX_TOTAL_JPEG = 128*1024*1024
MAX_PIXELS = 120_000_000

@dataclass(frozen=True)
class Layout:
    model: str
    storage: tuple[int,int]
    crop: tuple[int,int]
    origin: tuple[int,int]
    jpeg_ranges: tuple[tuple[int,int], ...]
    compression: int | None

class Reader:
    def __init__(self, file):
        self.file = file
        self.size = os.fstat(file.fileno()).st_size
        header = self.read(0,8)
        if header[:2] == b"II":
            self.endian = "<"
        elif header[:2] == b"MM":
            self.endian = ">"
        else:
            raise LayoutError("Not a classic TIFF/ARW header")
        if self.unpack("H",header[2:4])[0] != 42:
            raise LayoutError("Unsupported TIFF header")
        self.first = self.unpack("I",header[4:])[0]
        if self.first < 8:
            raise LayoutError("Invalid first IFD")
    def unpack(self, fmt, content):
        return struct.unpack(self.endian+fmt,content)
    def read(self, offset, length):
        if offset<0 or length<0 or offset>self.size or length>self.size-offset:
            raise LayoutError("TIFF offset/length exceeds file size")
        self.file.seek(offset)
        data=self.file.read(length)
        if len(data)!=length:
            raise LayoutError("Short read")
        return data
    def values(self, typ, count, value_bytes):
        fmt={1:"B",3:"H",4:"I",13:"I"}.get(typ)
        if typ==2:  # bounded ASCII string only
            if not 1<=count<=256: raise LayoutError("Unreasonable ASCII tag size")
            raw=value_bytes[:count] if count<=4 else self.read(self.unpack("I",value_bytes)[0],count)
            return raw.split(b"\0",1)[0].decode("ascii","replace").strip()
        if not fmt or not 1<=count<=MAX_VALUES:
            raise LayoutError("Unsupported TIFF field type/count")
        length=count*struct.calcsize(fmt)
        raw=value_bytes[:length] if length<=4 else self.read(self.unpack("I",value_bytes)[0],length)
        return self.unpack(str(count)+fmt,raw)
    def ifd(self, offset):
        if offset<8: raise LayoutError("Invalid IFD offset")
        n=self.unpack("H",self.read(offset,2))[0]
        if n>MAX_ENTRIES:
            raise LayoutError("Too many TIFF entries")
        table=self.read(offset+2,12*n+4)
        tags={}
        for i in range(n):
            entry=table[i*12:(i+1)*12]
            tag,typ,count=self.unpack("HHI",entry[:8])
            if tag in WANTED:
                if tag in tags: raise LayoutError("Duplicate TIFF tag")
                tags[tag]=self.values(typ,count,entry[8:])
        return tags,self.unpack("I",table[12*n:])[0]
    def directories(self):
        todo=[self.first]
        visited=set()
        result=[]
        while todo:
            off=todo.pop(0)
            if not off: continue
            if off in visited:
                raise LayoutError("Repeated/cyclic TIFF IFD")
            if len(visited)>=MAX_IFDS:
                raise LayoutError("Too many TIFF IFDs")
            visited.add(off)
            tags,nxt=self.ifd(off)
            result.append(tags)
            children=tags.get(SUBIFDS,())
            if not isinstance(children,tuple) or len(children)>MAX_IFDS:
                raise LayoutError("Invalid SubIFD offsets")
            todo.extend(x for x in children if x)
            if nxt: todo.append(nxt)
        return result

def scalar(tags,key,default=None):
    vals=tags.get(key)
    return vals[0] if isinstance(vals,tuple) and len(vals)==1 else default

def matching_pair(tags, keys, description):
    vals=[tags[k] for k in keys if k in tags]
    if not vals or not all(isinstance(v,tuple) and len(v)==2 and v==vals[0] for v in vals):
        raise LayoutError(f"Missing/conflicting {description}")
    return vals[0]

def raw_range_ok(reader,tags):
    # Check the declared raw strip/tile ranges exist, without reading raw pixels.
    for a,b in ((STRIP_OFFSETS,STRIP_COUNTS),(TILE_OFFSETS,TILE_COUNTS)):
        starts=tags.get(a); lengths=tags.get(b)
        if starts is None and lengths is None:
            continue
        if not isinstance(starts,tuple) or not isinstance(lengths,tuple) or not starts or len(starts)!=len(lengths):
            return False
        if all(8<=off<reader.size and 0<n<=reader.size-off for off,n in zip(starts,lengths)):
            return True
    return False

def read_layout(reader):
    dirs=reader.directories()
    first=dirs[0]
    if str(first.get(MAKE,"")).upper()!="SONY":
        raise LayoutError("Not a verified Sony TIFF/ARW")
    orientation=scalar(first,ORIENTATION)
    if orientation is None:
        raise LayoutError("Missing or ambiguous Sony RAW orientation")
    if orientation!=1:
        raise Skip("Rotated or mirrored Sony RAW orientation; skipped")
    # CFA raw directory, not the 8-bit JPEG reduced-image directories.
    raw=[d for d in dirs if scalar(d,PHOTOMETRIC)==32803 and scalar(d,SUBFILE,0)==0]
    if len(raw)!=1:
        raise LayoutError("No unique CFA RAW directory")
    data=raw[0]
    if ORIENTATION in data and scalar(data,ORIENTATION)!=1:
        raise Skip("Rotated or mirrored RAW directory; skipped")
    sw,sh=scalar(data,WIDTH,0),scalar(data,HEIGHT,0)
    cw,ch=matching_pair(data,(DEFAULT_SIZE,SONY_SIZE),"effective RAW crop size")
    x,y=matching_pair(data,(DEFAULT_ORIGIN,SONY_ORIGIN),"effective RAW crop origin")
    if not (0<sw<=32768 and 0<sh<=32768 and 320<=cw<=sw and 320<=ch<=sh and
            0<=x<=sw-cw and 0<=y<=sh-ch and cw*ch<=MAX_PIXELS and
            cw/sw>=.90 and ch/sh>=.90):
        raise LayoutError("RAW crop not a trusted near-full sensor region")
    if not raw_range_ok(reader,data):
        raise LayoutError("Missing or truncated declared RAW data")
    ranges=[]
    for tags in dirs:
        if tags is data or not scalar(tags,SUBFILE,0)&1:
            continue
        if ORIENTATION in tags and scalar(tags,ORIENTATION)!=1:
            continue
        if scalar(tags,COMPRESSION) not in (6,7):
            continue
        off,n=scalar(tags,JPEG_OFFSET),scalar(tags,JPEG_LENGTH)
        if off is None or n is None or off<8 or n<4 or n>MAX_JPEG or off>reader.size-n:
            continue
        if (off,n) not in ranges: ranges.append((off,n))
    return Layout(str(first.get(MODEL,"")), (sw,sh),(cw,ch),(x,y),tuple(ranges),scalar(data,COMPRESSION))

def direct_preview(path, validator, notes):
    """Return (largest verified JPEG or None, independently verified layout or None)."""
    from PIL import Image
    import io
    if Path(path).suffix.lower()!=".arw": return None,None
    layout=None
    try:
        with Path(path).open("rb") as file:
            reader=Reader(file)
            layout=read_layout(reader)
            sw,sh=layout.storage
            cw,ch=layout.crop
            notes.append(f"ARW TIFF RAW={sw}x{sh}; effective={cw}x{ch}")
            # Inspect JPEG headers first, so only the highest-resolution valid
            # candidate needs a full RGB decode. Fall back to smaller on error.
            candidates=[]
            total=0
            for off,n in layout.jpeg_ranges:
                if total+n>MAX_TOTAL_JPEG: continue
                total+=n
                try:
                    data=reader.read(off,n)
                    if data[:2]!=b"\xff\xd8": continue
                    with Image.open(io.BytesIO(data)) as im:
                        if im.format!="JPEG" or min(im.size)<320 or im.width*im.height>MAX_PIXELS:
                            continue
                        candidates.append((im.width*im.height,data))
                except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                    continue
            source=f"ARW TIFF JPEG (effective crop {cw}x{ch}; no LibRaw)"
            for _,data in sorted(candidates,key=lambda item:item[0],reverse=True):
                image=validator(data,cw,ch,source,notes)
                if image is not None: return image,layout
            notes.append("ARW TIFF: no matching usable JPEG")
    except (OSError, LayoutError, struct.error) as e:
        notes.append(f"ARW TIFF: {e}")
    return None,layout
