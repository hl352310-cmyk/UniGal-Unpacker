"""G00 解码边界与错误恢复测试（补充 test_g00.py 未覆盖的分支）。

聚焦纯算法层的健壮性，全部通过公开/内部入口断言真实语义：
  - LZSS 解码器对截断流、回溯越界、回溯溢出、flag 重载的处理
  - decode_g00 的头部长度/类型错误、各 type 的压缩长度不匹配、
    type1 调色板缺失与索引不足
  - is_g00 的尺寸守卫（w=0 / w>8192）
"""

from __future__ import annotations

import struct

import pytest

from unigal.engines.g00 import g00


def _hdr(t: int, w: int, h: int, cs: int, us: int) -> bytes:
    """13 字节 G00 头：type + w + h + cs + us。"""
    return struct.pack("<BHHII", t, w, h, cs, us)


def _lzss_all_literals(data: bytes) -> bytes:
    out = bytearray()
    for i in range(0, len(data), 8):
        chunk = data[i:i + 8]
        out.append((1 << len(chunk)) - 1)
        out += chunk
    return bytes(out)


class TestLzssDecompress:
    """直接测 LZSS 内核（expected 取小值，确保走纯 Python 分支，结果与 JIT 一致）。"""

    def test_flag_reload_after_8_tokens(self):
        # 第一个 flag 覆盖 8 个字面量后需重载 flag 字节
        payload = bytes([0xFF]) + b"12345678" + bytes([0xFF]) + b"9"
        assert g00._decompress(payload, 9) == b"123456789"

    def test_truncated_literal_stream(self):
        # 像素模式(need=3)下 flag 声称有字面量但不足 3 字节 → 截断后解压不完整
        with pytest.raises(g00.G00Error, match="解压不完整"):
            g00._decompress(bytes([0x07, 0x41]), 3, pixel=True)

    def test_truncated_backref_stream(self):
        # flag 声称回溯但剩余不足 2 字节（pos 仍在范围内）→ 解压不完整
        with pytest.raises(g00.G00Error, match="解压不完整"):
            g00._decompress(bytes([0x00, 0x41]), 3)

    def test_backref_offset_zero_rejected(self):
        # 回溯偏移为 0 属非法（无源可拷）
        payload = bytes([0b10]) + struct.pack("<H", 0x0000)
        with pytest.raises(g00.G00Error, match="越界"):
            g00._decompress(payload, 5)

    def test_backref_overshoot_truncates_to_expected(self):
        # 回溯长度超过 expected 时应在 expected 处截断，不越界写
        payload = bytes([0b01]) + b"A" + struct.pack("<H", 0x1F)  # off=1,len=17
        out = g00._decompress(payload, 5)
        assert out == b"A" * 5

    def test_literal_then_backref_roundtrip(self):
        # 1 字面量 + 回溯复制，验证像素/字节回溯基础正确
        payload = bytes([0b01]) + b"X" + struct.pack("<H", (1 << 4) | 3)  # off=1,len=5
        assert g00._decompress(payload, 6) == b"XXXXXX"


class TestDecodeHeaderErrors:
    def test_too_short(self):
        with pytest.raises(g00.G00Error, match="太短"):
            g00.decode_g00(b"\x00" * 5)

    def test_unsupported_type(self):
        with pytest.raises(g00.G00Error, match="不支持的 G00 类型"):
            g00.decode_g00(b"\x04" + b"\x00" * 20)

    def test_type0_cs_mismatch(self):
        data = _hdr(0, 2, 1, 999, 8) + bytes([0x07]) + b"\xff\x00\x00" * 2
        with pytest.raises(g00.G00Error, match="type0 压缩长度不匹配"):
            g00.decode_g00(data)

    def test_type1_cs_mismatch(self):
        data = _hdr(1, 1, 1, 999, 8) + b"\x00" * 10
        with pytest.raises(g00.G00Error, match="type1 压缩长度不匹配"):
            g00.decode_g00(data)

    def test_type1_palette_missing(self):
        # 解压后仅 1 字节，不足以读 pal_len
        payload = _lzss_all_literals(b"\x00")
        data = _hdr(1, 1, 1, 8 + len(payload), 1) + payload
        with pytest.raises(g00.G00Error, match="调色板缺失"):
            g00.decode_g00(data)

    def test_type1_index_data_short(self):
        # pal_len=1, 调色板 4 字节，w*h=4 但只给 2 个索引
        raw = struct.pack("<H", 1) + b"\xff\x00\x00\xff" + b"\x00\x01"
        payload = _lzss_all_literals(raw)
        data = _hdr(1, 2, 2, 8 + len(payload), len(raw)) + payload
        with pytest.raises(g00.G00Error, match="索引数据不足"):
            g00.decode_g00(data)


class TestIsG00Guards:
    """尺寸守卫：w=0 与 w>8192 在补丁前后都应判为非法。"""

    def test_zero_width(self):
        assert not g00.is_g00(_hdr(0, 0, 4, 0, 0) + b"\x00" * 20)

    def test_zero_height(self):
        assert not g00.is_g00(_hdr(0, 4, 0, 0, 0) + b"\x00" * 20)

    def test_width_over_8192(self):
        assert not g00.is_g00(_hdr(0, 9000, 4, 0, 0) + b"\x00" * 20)

    def test_too_short(self):
        assert not g00.is_g00(b"\x00" * 12)

    def test_unsupported_type(self):
        assert not g00.is_g00(_hdr(7, 4, 4, 0, 0) + b"\x00" * 20)
