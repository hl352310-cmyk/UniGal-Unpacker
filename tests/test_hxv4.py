"""HXV4 加密检测测试。

两层目标：
1. 正例：真实布局的 XP3v2（0x80 包装）索引里含 ``Hxv4`` chunk 时能识别；
2. 防御：索引偏移/包装/length/zlib 任一处损坏都必须**安静地**返回
   False/None，不能对畸形文件抛异常（GUI 拖入损坏文件时就在走这条路径）。
"""

from __future__ import annotations

import struct
import zlib

import pytest

from unigal.engines.kirikiri import hxv4

MAGIC = b"XP3\r\n \n\x1a\x8b\x67\x01"


def _xp3v2_with_index(index: bytes) -> bytes:
    head = b"XP3\r\n \n\x1a\x8b\x67\x01" + struct.pack("<Q", 23) + struct.pack("<I", 1)
    fake = b"\x80" + struct.pack("<Q", 0)
    true_off = len(head) + 17
    comp = zlib.compress(index)
    true = b"\x01" + struct.pack("<Q", len(comp)) + struct.pack("<Q", len(index)) + comp
    return head + fake + struct.pack("<Q", true_off) + true


def _chunk(tag: bytes, body: bytes) -> bytes:
    return tag + struct.pack("<Q", len(body)) + body


def _index_with(*chunks: bytes) -> bytes:
    return b"".join(chunks)


def _hxv4_body(offset: int = 0x11, size: int = 0x22, flags: int = 1) -> bytes:
    """Hxv4 描述符体：u64 offset + u32 size + u16 flags = 14 字节。"""
    return struct.pack("<QI", offset, size) + struct.pack("<H", flags)


def _xp3_plain_index(index: bytes, *, flag: int = 0, orig_len: int | None = None,
                     wrap: bool = False) -> bytes:
    """按真实布局拼一个 XP3：magic + u64 索引偏移 + 索引（可选 0x80 包装）。"""
    body = index if flag == 0 else zlib.compress(index)
    chunk = bytes([flag]) + struct.pack("<Q", len(body))
    if flag == 1:
        chunk += struct.pack("<Q", len(index) if orig_len is None else orig_len)
    chunk += body
    if not wrap:
        return MAGIC + struct.pack("<Q", len(MAGIC) + 8) + chunk
    # 0x80 包装占 17 字节：flag(1) + 8 字节填充 + u64 真索引偏移
    true_off = len(MAGIC) + 8 + 17
    return (
        MAGIC
        + struct.pack("<Q", len(MAGIC) + 8)
        + b"\x80"
        + struct.pack("<Q", 0)
        + struct.pack("<Q", true_off)
        + chunk
    )


class TestHxv4Detection:
    def test_detects_hxv4_chunk(self):
        data = _xp3v2_with_index(b"Hxv4" + struct.pack("<II", 2, 4) + b"File" + b"\x00" * 40)
        assert hxv4.detect_hxv4(data)

    def test_plain_index_not_detected(self):
        data = _xp3v2_with_index(b"File" + b"\x00" * 60)
        assert not hxv4.detect_hxv4(data)

    def test_non_xp3_not_detected(self):
        assert not hxv4.detect_hxv4(b"YPF\x00" + b"\x00" * 100)

    def test_hash_filename(self):
        assert hxv4.looks_like_hxv4_filename("159c000802463c80931b0524fc52716c.png")
        assert not hxv4.looks_like_hxv4_filename("bg001.png")
        assert not hxv4.looks_like_hxv4_filename("scenario/story.scn")

    def test_uncompressed_index_with_hxv4(self):
        """flag=0（明文索引）也必须能识别 —— HXV4 的索引本身不加密。"""
        data = _xp3_plain_index(_chunk(b"Hxv4", _hxv4_body()))
        assert hxv4.detect_hxv4(data)

    def test_short_and_bad_magic(self):
        assert not hxv4.detect_hxv4(b"")
        assert not hxv4.detect_hxv4(b"XP3" + b"\x00" * 40)


class TestDetectHxv4RejectsMalformed:
    """畸形输入逐项打靶：每一条都是 ``detect_hxv4`` 里的一处防护。"""

    @pytest.mark.parametrize("idx", [0, 0xFFFFFFFF, 1_000_000])
    def test_index_offset_out_of_range(self, idx):
        data = MAGIC + struct.pack("<Q", idx) + b"\x00" * 64
        assert not hxv4.detect_hxv4(data)

    def test_wrapper_truncated(self):
        """0x80 包装本身不足 17 字节（总长仍 >= 32，绕过长度前置校验）。"""
        data = MAGIC + struct.pack("<Q", len(MAGIC) + 8) + b"\x80" + b"\x00" * 13
        assert len(data) < len(MAGIC) + 8 + 17
        assert not hxv4.detect_hxv4(data)

    def test_wrapper_points_out_of_range(self):
        bad = MAGIC + struct.pack("<Q", len(MAGIC) + 8)
        bad += b"\x80" + struct.pack("<Q", 0) + struct.pack("<Q", 0xFFFFFF)
        assert not hxv4.detect_hxv4(bad + b"\x00" * 16)

    def test_unknown_index_flag(self):
        data = bytearray(_xp3_plain_index(b"\x00" * 32))
        data[len(MAGIC) + 8] = 0x7F          # 非法 flag
        assert not hxv4.detect_hxv4(bytes(data))

    def test_index_length_overflows_file(self):
        """length 字段声明得比文件还长。"""
        body = b"Hxv4" + b"\x00" * 40
        data = MAGIC + struct.pack("<Q", len(MAGIC) + 8)
        data += b"\x00" + struct.pack("<Q", len(body) + 4096) + body
        assert not hxv4.detect_hxv4(data)

    def test_corrupt_zlib_index(self):
        """flag=1 但数据不是合法 zlib 流。"""
        data = bytearray(_xp3_plain_index(b"\x00" * 32))
        base = len(MAGIC) + 8
        data[base] = 1                                   # 改成压缩索引
        struct.pack_into("<Q", data, base + 1, 32)       # 长度
        struct.pack_into("<Q", data, base + 9, 32)       # 原始长度
        data[base + 17:base + 17 + 32] = b"\xde\xad" * 16
        assert not hxv4.detect_hxv4(bytes(data))


class TestFindHxv4Descriptor:
    def test_returns_offset_size_flags(self):
        index = _index_with(
            _chunk(b"File", b"\x00" * 32),
            _chunk(b"Hxv4", _hxv4_body(offset=0x1234, size=0x567, flags=1)),
        )
        desc = hxv4.find_hxv4_descriptor(_xp3_plain_index(index))
        assert desc == (0x1234, 0x567, 1)

    def test_none_when_chunk_absent(self):
        index = _index_with(_chunk(b"File", b"\x00" * 32))
        assert hxv4.find_hxv4_descriptor(_xp3_plain_index(index)) is None

    def test_short_hxv4_body_skipped(self):
        """Hxv4 体不足 14 字节时拿不到三要素，视为没有描述符。"""
        index = _index_with(_chunk(b"Hxv4", b"\x01\x02\x03"))
        assert hxv4.find_hxv4_descriptor(_xp3_plain_index(index)) is None

    def test_not_xp3(self):
        assert hxv4.find_hxv4_descriptor(b"NOTXP3" + b"\x00" * 40) is None

    @pytest.mark.parametrize("idx", [0, 0xFFFF_FFFF])
    def test_index_offset_out_of_range(self, idx):
        data = MAGIC + struct.pack("<Q", idx) + b"\x00" * 64
        assert hxv4.find_hxv4_descriptor(data) is None

    def test_wrapper_truncated(self):
        data = MAGIC + struct.pack("<Q", len(MAGIC) + 8) + b"\x80" + b"\x00" * 13
        assert not hxv4.find_hxv4_descriptor(data)

    def test_wrapper_points_out_of_range(self):
        bad = MAGIC + struct.pack("<Q", len(MAGIC) + 8)
        bad += b"\x80" + struct.pack("<Q", 0) + struct.pack("<Q", 0xFFFFFF)
        assert hxv4.find_hxv4_descriptor(bad + b"\x00" * 16) is None

    def test_unknown_index_flag(self):
        data = bytearray(_xp3_plain_index(b"\x00" * 32))
        data[len(MAGIC) + 8] = 0x7F
        assert hxv4.find_hxv4_descriptor(bytes(data)) is None

    def test_index_length_overflows_file(self):
        body = b"Hxv4" + b"\x00" * 40
        data = MAGIC + struct.pack("<Q", len(MAGIC) + 8)
        data += b"\x00" + struct.pack("<Q", len(body) + 4096) + body
        assert hxv4.find_hxv4_descriptor(data) is None

    def test_corrupt_zlib_index(self):
        data = bytearray(_xp3_plain_index(b"\x00" * 32))
        base = len(MAGIC) + 8
        data[base] = 1
        struct.pack_into("<Q", data, base + 1, 32)
        struct.pack_into("<Q", data, base + 9, 32)
        data[base + 17:base + 17 + 32] = b"\xde\xad" * 16
        assert hxv4.find_hxv4_descriptor(bytes(data)) is None

    def test_wrapped_index_still_parsed(self):
        """0x80 包装下的真索引也要能找到 Hxv4 描述符。"""
        index = _index_with(_chunk(b"Hxv4", _hxv4_body(offset=8, size=16, flags=0)))
        desc = hxv4.find_hxv4_descriptor(_xp3_plain_index(index, wrap=True))
        assert desc == (8, 16, 0)
