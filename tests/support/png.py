"""A small PNG reader for the icon tests: size, and the pixels of 8-bit RGB or RGBA images."""
import struct
import zlib
from pathlib import Path

SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {2: 3, 6: 4}  # colour type -> channels (RGB, RGBA)


def _chunks(data: bytes):
    assert data[:8] == SIGNATURE, "not a PNG"
    pos = 8
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        yield kind, data[pos + 8:pos + 8 + length]
        pos += 12 + length


def size(path: Path) -> tuple[int, int]:
    kind, ihdr = next(_chunks(path.read_bytes()))
    assert kind == b"IHDR"
    return struct.unpack(">II", ihdr[:8])


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def alphas(path: Path) -> list[int]:
    """Every pixel's alpha (255 throughout for an RGB image)."""
    chunks = list(_chunks(path.read_bytes()))
    width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", chunks[0][1])
    assert depth == 8 and colour in _CHANNELS and interlace == 0, (depth, colour, interlace)
    n = _CHANNELS[colour]
    raw = zlib.decompress(b"".join(body for kind, body in chunks if kind == b"IDAT"))
    stride = width * n
    prev = bytearray(stride)
    out: list[int] = []
    for y in range(height):
        line = raw[y * (stride + 1):(y + 1) * (stride + 1)]
        f, row = line[0], bytearray(line[1:])
        if f == 1:  # Sub
            for i in range(n, stride):
                row[i] = (row[i] + row[i - n]) & 0xFF
        elif f == 2:  # Up
            row = bytearray((x + p) & 0xFF for x, p in zip(row, prev))
        elif f == 3:  # Average
            for i in range(stride):
                row[i] = (row[i] + ((row[i - n] if i >= n else 0) + prev[i]) // 2) & 0xFF
        elif f == 4:  # Paeth
            for i in range(stride):
                left, corner = (row[i - n], prev[i - n]) if i >= n else (0, 0)
                row[i] = (row[i] + _paeth(left, prev[i], corner)) & 0xFF
        out.extend(row[n - 1::n] if n == 4 else [255] * width)
        prev = row
    return out
