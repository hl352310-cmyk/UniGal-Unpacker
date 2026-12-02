"""RealLive G00 位图解码测试。"""

from __future__ import annotations

import struct
import tempfile
import zlib
from pathlib import Path

import pytest

from unigal import G00Adapter, default_registry
from unigal.engines.g00 import g00


def _png_ihdr(png: bytes) -> tuple[int, int, int]:
    return struct.unpack_from(">IIB", png, 16)  # width, height, bitdepth


def _lzss_literal(*pixels: bytes) -> bytes:
    """构造 flag=全字面量 + 像素数据的 LZSS 流。"""
    flag = (1 << len(pixels)) - 1
    return bytes([flag]) + b"".join(pixels)


def _g00_header(t: int, w: int, h: int, cs: int, us: int) -> bytes:
    """G00 头：type(u8) + width(u16) + height(u16) + cs(u32) + us(u32) = 13B。"""
    return struct.pack("<BHHII", t, w, h, cs, us)


def _build_type0(w: int, h: int, pixels: bytes) -> bytes:
    payload = _lzss_literal(*(pixels[i:i + 3] for i in range(0, len(pixels), 3)))
    cs = 8 + len(payload)
    us = w * h * 4
    return _g00_header(0, w, h, cs, us) + payload


def _lzss_all_literals(data: bytes) -> bytes:
    """把任意字节流编码为全字面量的 LZSS（每 8 字节一组 flag=0xFF）。"""
    out = bytearray()
    for i in range(0, len(data), 8):
        chunk = data[i:i + 8]
        out.append((1 << len(chunk)) - 1)  # 本组全是字面量
        out += chunk
    return bytes(out)


def _build_type1(w: int, h: int, palette: list[bytes], indices: bytes) -> bytes:
    """type1 调色板图：u16 pal_len + RGBA 调色板 + 索引，LZSS 字面量压缩。"""
    raw = struct.pack("<H", len(palette)) + b"".join(palette) + indices
    payload = _lzss_all_literals(raw)
    return _g00_header(1, w, h, 8 + len(payload), len(raw)) + payload


class TestG00Parsing:
    def test_type0_decode(self):
        pixels = b"\xff\x00\x00" + b"\x00\xff\x00" + b"\x00\x00\xff" + b"\xff\xff\xff"
        data = _build_type0(2, 2, pixels)
        assert g00.is_g00(data)
        png = g00.decode_g00(data)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        w, h, depth = _png_ihdr(png)
        assert (w, h, depth) == (2, 2, 8)

    def test_type0_backref(self):
        # flag=0b01: bit0=1 字面量红；bit1=0 backref(offset=1像素, length=1像素)
        # u16 = (1 << 4) | 0 = 0x0010 → off=3, ln=3
        payload = bytes([0b01]) + b"\xff\x00\x00" + struct.pack("<H", 0x0010)
        data = _g00_header(0, 2, 1, 8 + len(payload), 8) + payload
        png = g00.decode_g00(data)
        w, h, _ = _png_ihdr(png)
        assert (w, h) == (2, 1)

    def test_type1_palette_decode(self):
        palette = [b"\xff\x00\x00\xff", b"\x00\xff\x00\xff", b"\x00\x00\xff\xff"]
        data = _build_type1(2, 1, palette, bytes([0, 1, 1, 2]))
        assert g00.is_g00(data)
        png = g00.decode_g00(data)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert _png_ihdr(png)[:2] == (2, 1)

    def test_type1_bad_index(self):
        palette = [b"\xff\x00\x00\xff"]
        data = _build_type1(1, 1, palette, bytes([9]))  # 索引 9 越界
        with pytest.raises(g00.G00Error, match="越界"):
            g00.decode_g00(data)

    def test_type0_invalid_backref(self):
        payload = bytes([0b10]) + struct.pack("<H", 0x0010)  # backref at start
        data = _g00_header(0, 2, 1, 8 + len(payload), 8) + payload
        with pytest.raises(g00.G00Error, match="越界"):
            g00.decode_g00(data)

    def test_type3_requires_jpeg(self):
        # type3 现已支持（256 字节 XOR 表混淆的 JPEG）；
        # 全零 payload XOR 后不是 JPEG，应被拒绝。
        data = b"\x03" + struct.pack("<HH", 1920, 1080) + b"\x00" * 20
        assert not g00.is_g00(data, len(data))
        with pytest.raises(g00.G00Error, match="不是 JPEG"):
            g00.decode_g00(data)

    def test_rejects_bad_size(self):
        data = _build_type0(2, 2, b"\xff\x00\x00" * 4)
        bad = bytearray(data)
        struct.pack_into("<I", bad, 5, 999)  # broken compressed_size
        assert not g00.is_g00(bytes(bad))


class TestG00Adapter:
    def test_can_handle(self, tmp_path: Path):
        p = tmp_path / "test.g00"
        p.write_bytes(_build_type0(2, 2, b"\xff\x00\x00" * 4))
        assert G00Adapter().can_handle(p)
        assert "g00" in {a.engine_id for a in default_registry().all()}

    def test_unpack_to_png(self, tmp_path: Path):
        p = tmp_path / "sprite.g00"
        p.write_bytes(_build_type0(2, 2, b"\xff\x00\x00" * 4))
        out = tmp_path / "out"
        result = G00Adapter().unpack(p, out)
        assert result.failed == 0
        assert len(result.items) == 1
        assert result.items[0].path.name == "sprite.png"
        assert result.items[0].path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
