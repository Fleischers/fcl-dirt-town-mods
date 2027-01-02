#!/usr/bin/env python3
"""Deterministic pure-Python 16-bit and 8-bit grayscale PNG reader/writer.

Dirt Town's `heightmap` recipe tool expects a true 16-bit single-channel
grayscale PNG (`bit_depth = 16`, `color_type = 0`, values `0..65535` big-endian
per PNG specification), while `cover` / `vegetation_cover` masks use 8-bit
single-channel grayscale PNGs (`bit_depth = 8`, `color_type = 0`, 1-based).

Writing PNG chunks directly with stdlib `struct` + `zlib` avoids any `numpy`
dependency and avoids Pillow 16-bit mode differences across versions.
"""

from __future__ import annotations

import pathlib
import struct
import zlib


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _make_chunk(chunk_type: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(chunk_type)
    crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + chunk_type + payload + struct.pack(">I", crc)


def write_png16_grayscale(path: pathlib.Path, width: int, height: int, rows_u16: list[list[int]]) -> None:
    """Write a true 16-bit grayscale PNG (color_type=0, bit_depth=16)."""
    if len(rows_u16) != height:
        raise ValueError(f"Expected {height} rows, got {len(rows_u16)}")
    ihdr = struct.pack(">IIBBBBB", width, height, 16, 0, 0, 0, 0)
    raw_scanlines = bytearray()
    row_fmt = f">{width}H"
    for r in rows_u16:
        if len(r) != width:
            raise ValueError(f"Expected row width {width}, got {len(r)}")
        raw_scanlines.append(0)  # Filter type 0 (None)
        raw_scanlines.extend(struct.pack(row_fmt, *r))

    compressed = zlib.compress(bytes(raw_scanlines), level=6)
    data = (
        PNG_SIGNATURE
        + _make_chunk(b"IHDR", ihdr)
        + _make_chunk(b"IDAT", compressed)
        + _make_chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def write_png8_grayscale(path: pathlib.Path, width: int, height: int, rows_u8: list[list[int]]) -> None:
    """Write an 8-bit grayscale PNG (color_type=0, bit_depth=8)."""
    if len(rows_u8) != height:
        raise ValueError(f"Expected {height} rows, got {len(rows_u8)}")
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    raw_scanlines = bytearray()
    for r in rows_u8:
        if len(r) != width:
            raise ValueError(f"Expected row width {width}, got {len(r)}")
        raw_scanlines.append(0)  # Filter type 0 (None)
        raw_scanlines.extend(bytes(r))

    compressed = zlib.compress(bytes(raw_scanlines), level=6)
    data = (
        PNG_SIGNATURE
        + _make_chunk(b"IHDR", ihdr)
        + _make_chunk(b"IDAT", compressed)
        + _make_chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def inspect_png_ihdr(path: pathlib.Path) -> dict:
    """Read PNG signature and IHDR header fields without decoding full image."""
    b = path.read_bytes()
    if len(b) < 33 or b[:8] != PNG_SIGNATURE:
        raise ValueError(f"{path} is not a valid PNG file")
    length, ctype = struct.unpack_from(">I4s", b, 8)
    if ctype != b"IHDR" or length != 13:
        raise ValueError(f"{path} has malformed IHDR chunk")
    width, height, bit_depth, color_type, comp, filt, interlace = struct.unpack_from(">IIBBBBB", b, 16)
    return {
        "width": width,
        "height": height,
        "bit_depth": bit_depth,
        "color_type": color_type,
        "compression": comp,
        "filter": filt,
        "interlace": interlace,
    }


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png_grayscale(path: pathlib.Path) -> tuple[int, int, int, list[list[int]]]:
    """Decode an 8-bit or 16-bit non-interlaced grayscale PNG into integer rows."""
    b = path.read_bytes()
    info = inspect_png_ihdr(path)
    if info["color_type"] != 0 or info["bit_depth"] not in (8, 16) or info["interlace"] != 0:
        raise ValueError(f"Unsupported PNG format in {path}: {info}")

    width = info["width"]
    height = info["height"]
    bpp = 2 if info["bit_depth"] == 16 else 1
    stride = width * bpp

    idat_parts = []
    off = 8
    while off < len(b):
        length, ctype = struct.unpack_from(">I4s", b, off)
        payload = b[off + 8 : off + 8 + length]
        if ctype == b"IDAT":
            idat_parts.append(payload)
        elif ctype == b"IEND":
            break
        off += 12 + length

    raw = zlib.decompress(b"".join(idat_parts))
    expected_len = height * (1 + stride)
    if len(raw) != expected_len:
        raise ValueError(f"Decompressed size mismatch: {len(raw)} != {expected_len}")

    rows: list[list[int]] = []
    prev = bytearray(stride)
    pos = 0
    row_fmt = f">{width}H"
    for _ in range(height):
        ftype = raw[pos]
        cur = bytearray(raw[pos + 1 : pos + 1 + stride])
        pos += 1 + stride
        if ftype == 1:  # Sub
            for i in range(bpp, stride):
                cur[i] = (cur[i] + cur[i - bpp]) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                cur[i] = (cur[i] + prev[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                up = prev[i]
                up_left = prev[i - bpp] if i >= bpp else 0
                cur[i] = (cur[i] + _paeth(left, up, up_left)) & 0xFF
        elif ftype != 0:
            raise ValueError(f"Unsupported PNG filter {ftype}")

        if bpp == 2:
            rows.append(list(struct.unpack(row_fmt, cur)))
        else:
            rows.append(list(cur))
        prev = cur

    return width, height, info["bit_depth"], rows
