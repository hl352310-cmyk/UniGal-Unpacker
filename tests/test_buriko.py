"""BURIKO ARC20 解析 / DSC 解压 / BSE 解密测试。"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from unigal.engines.buriko import arc
from unigal.engines.buriko.classify import classify
from unigal.core.models import ResourceKind


def _build_arc(entries: list[tuple[str, bytes]], *, magic: bytes = arc.MAGIC) -> bytes:
    """构造最小 ARC20 归档（数据不压缩）。"""
    head = magic + struct.pack("<I", len(entries))
    base = len(head) + arc.ENTRY_SIZE * len(entries)
    index = b""
    data = b""
    for name, content in entries:
        rec = bytearray(arc.ENTRY_SIZE)
        raw = name.encode("cp932")
        rec[: len(raw)] = raw
        struct.pack_into("<I", rec, 0x60, len(data))
        struct.pack_into("<I", rec, 0x64, len(content))
        index += rec
        data += content
    return head + index + data


class TestArc20Parse:
    def test_parse_entries(self):
        data = _build_arc([("bg001.bmp", b"hello"), ("scn/_bp", b"world")])
        entries = arc.parse_arc(data)
        assert [e.name for e in entries] == ["bg001.bmp", "scn/_bp"]
        assert entries[0].offset == 16 + 2 * 128
        assert entries[1].size == 5

    def test_extract_raw(self):
        data = _build_arc([("a.txt", b"plain data")])
        entry = arc.parse_arc(data)[0]
        assert arc.extract_entry(data, entry) == b"plain data"

    def test_wrong_magic(self):
        with pytest.raises(ValueError, match="不是"):
            arc.parse_arc(_build_arc([("x", b"y")], magic=b"NOPE ARC20"))

    def test_entry_out_of_bounds(self):
        data = bytearray(_build_arc([("a", b"b")]))
        struct.pack_into("<I", data, 16 + 0x64, 99999)
        with pytest.raises(ValueError, match="越界"):
            arc.parse_arc(bytes(data))


class TestBse:
    def test_generators_are_deterministic(self):
        a = arc._BseGenerator100(0x12345678)
        b = arc._BseGenerator100(0x12345678)
        assert [a.next_key() for _ in range(8)] == [b.next_key() for _ in range(8)]
        a = arc._BseGenerator101(0x12345678)
        b = arc._BseGenerator101(0x12345678)
        assert [a.next_key() for _ in range(8)] == [b.next_key() for _ in range(8)]

    def test_decrypt_bse_runs_without_error(self):
        # 解密是原地的置换+旋转，需覆盖每个字节恰好一次
        header = bytearray(range(0x40))
        arc._decrypt_bse(header, arc._BseGenerator100(0x12345678))
        assert len(header) == 0x40

    def test_non_bse_passthrough(self):
        assert arc.strip_bse(b"ordinary data") == b"ordinary data"


class TestDsc:
    def test_rot_helpers(self):
        assert arc._rotl8(0b10000001, 1) == 0b00000011
        assert arc._rotr8(0b00000011, 1) == 0b10000001

    def test_bad_dsc_header(self):
        with pytest.raises(ValueError):
            arc.decompress_dsc(b"not dsc")


class TestClassify:
    def test_kinds(self):
        assert classify("bg/bg001.bmp") == ResourceKind.BACKGROUND
        assert classify("voice/v001.ogg") == ResourceKind.AUDIO
        assert classify("scn/_bp") == ResourceKind.SCRIPT
        assert classify("unknown.xyz") == ResourceKind.MISC
