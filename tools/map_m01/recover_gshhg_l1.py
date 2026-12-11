"""Recover a complete, CRC-checked L1 member from an incomplete upstream ZIP."""
import argparse
import hashlib
import struct
import zlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("partial", type=Path)
parser.add_argument("out", type=Path)
a = parser.parse_args()
keep = {"README.TXT", "SHAPEFILES.TXT", "LICENSE.TXT", "COPYING.LESSERv3",
        "GSHHS_f_L1.prj", "GSHHS_f_L1.shp"}
recovered = {}
with a.partial.open("rb") as src:
    while keep - recovered.keys():
        header = src.read(30)
        if header[:4] != b"PK\x03\x04":
            raise ValueError("L1 members unavailable in local ZIP records")
        _, _, flags, method, _, _, crc, compressed, size, n, e = struct.unpack("<I5H3I2H", header)
        name = src.read(n).decode("ascii").rsplit("/",1)[-1]
        src.seek(e, 1)
        if flags & 8 or compressed == 0xffffffff:
            raise ValueError("Unsupported ZIP local record")
        if name not in keep:
            src.seek(compressed, 1)
            continue
        content = src.read(compressed)
        if len(content) != compressed:
            raise ValueError("Download prefix is too short for the complete L1 member")
        if method not in (0, 8):
            raise ValueError("Unsupported ZIP compression")
        data = zlib.decompress(content,-15) if method == 8 else content
        if len(data) != size or zlib.crc32(data) != crc:
            raise ValueError(f"Member CRC or length mismatch: {name}")
        print(name, size, f"{crc:08x}", hashlib.sha256(data).hexdigest())
        recovered[name] = data
with ZipFile(a.out, "w", compression=ZIP_DEFLATED, compresslevel=3) as dst:
    for name, data in sorted(recovered.items()):
        dst.writestr(name, data)
