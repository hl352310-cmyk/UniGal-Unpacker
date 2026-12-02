"""G00 type3（Siglus JPEG-xor）解码测试。"""

from __future__ import annotations

import struct

import pytest

from unigal.engines.g00 import G00Adapter, g00


def _make_type3(jpeg_payload: bytes) -> bytes:
    t = g00.G00_XOR_T
    out = bytearray(jpeg_payload)
    for i in range(len(out)):
        out[i] ^= t[i & 0xFF]
    return b"\x03" + struct.pack("<HH", 64, 64) + bytes(out)


class TestG00Type3:
    def test_xor_table_size(self):
        assert len(g00.G00_XOR_T) == 256

    def test_roundtrip(self):
        # 最小 JPEG 头 + 尾（解码器只校验头）
        jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 32 + b"\xff\xd9"
        data = _make_type3(jpeg)
        assert g00.decode_g00(data) == jpeg

    def test_rejects_non_jpeg(self):
        data = _make_type3(b"not a jpeg at all")
        with pytest.raises(g00.G00Error, match="不是 JPEG"):
            g00.decode_g00(data)

    def test_cycle_wraps_at_256(self):
        # 超过 256 字节后表循环
        jpeg = b"\xff\xd8" + bytes(range(256)) * 2 + b"\xff\xd9"
        assert g00.decode_g00(_make_type3(jpeg)) == jpeg

    def test_type3_in_supported(self):
        assert 3 in g00.SUPPORTED_TYPES


class TestG00AdapterType3:
    def test_output_suffix(self, tmp_path):
        jpeg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 16 + b"\xff\xd9"
        p = tmp_path / "sprite.g00"
        p.write_bytes(_make_type3(jpeg))
        adapter = G00Adapter()
        assert adapter.can_handle(p)
        entries = adapter.list_entries(p)
        assert entries[0].name == "sprite.jpeg"
        result = adapter.unpack(p, tmp_path / "out")
        assert result.failed == 0
        assert len(result.items) == 1
        assert result.items[0].path.read_bytes() == jpeg
        assert result.items[0].metadata["decoded"] == "jpeg"
