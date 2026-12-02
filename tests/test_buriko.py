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


def _build_dsc(output: bytes, symbols: list[int]) -> bytes:
    """构造最小合法 DSC 流。symbols 为 Huffman 树里的字节符号（depth=1）。

    深度表按 ``(src - update_key()) & 0xFF`` 解码，这里反推 src。
    """
    dec = arc._BgiDecoderBase(b"", 0, 0, 0x20)
    keys = [dec.update_key() for _ in range(512)]
    depths = [1 if i in symbols else 0 for i in range(512)]
    table = bytes((d + k) & 0xFF for d, k in zip(depths, keys))

    bits = ""
    for c in output:
        idx = symbols.index(c)
        bits += "0" if idx == 0 else "1"
    bits += "0" * ((8 - len(bits) % 8) % 8)
    stream = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))

    head = bytearray(arc.DSC_MAGIC.ljust(0x10, b"\0"))
    head += struct.pack("<I", 0)  # key
    head += struct.pack("<II", len(output), len(output))  # size, dec_count
    head += b"\0" * (0x20 - len(head))
    return bytes(head) + table + stream


class TestDsc:
    def test_rot_helpers(self):
        assert arc._rotl8(0b10000001, 1) == 0b00000011
        assert arc._rotr8(0b00000011, 1) == 0b10000001

    def test_bad_dsc_header(self):
        with pytest.raises(ValueError):
            arc.decompress_dsc(b"not dsc")

    def test_huffman_decode(self):
        out = b"ABABBA"
        assert arc.decompress_dsc(_build_dsc(out, [0x41, 0x42])) == out

    def test_huffman_eof(self):
        # dec_count 比位流能提供的符号多 → 位流提前结束
        blob = bytearray(_build_dsc(b"AB", [0x41, 0x42]))
        struct.pack_into("<I", blob, 0x18, 100)
        with pytest.raises(ValueError, match="提前结束"):
            arc.decompress_dsc(bytes(blob))

    def test_single_symbol(self):
        # 只有一个符号时树会退化，但应能解码
        out = b"AAAA"
        assert arc.decompress_dsc(_build_dsc(out, [0x41])) == out


class TestClassify:
    def test_kinds(self):
        assert classify("bg/bg001.bmp") == ResourceKind.BACKGROUND
        assert classify("voice/v001.ogg") == ResourceKind.AUDIO
        assert classify("scn/_bp") == ResourceKind.SCRIPT
        assert classify("unknown.xyz") == ResourceKind.MISC


class TestBurikoAdapter:
    def test_list_and_unpack(self, tmp_path):
        from unigal import BurikoAdapter

        p = tmp_path / "autoload.arc"
        p.write_bytes(_build_arc([("bg/bg001.bmp", b"BM" + b"\0" * 14), ("scn/_bp", b"script")]))
        ad = BurikoAdapter()
        assert ad.can_handle(p)
        assert [e.name for e in ad.list_entries(p)] == ["bg/bg001.bmp", "scn/_bp"]
        result = ad.unpack(p, tmp_path / "out")
        assert result.failed == 0
        assert len(result.items) == 2
        assert result.items[0].path.read_bytes().startswith(b"BM")

    def test_can_handle_rejects_other(self, tmp_path):
        from unigal import BurikoAdapter

        p = tmp_path / "x.arc"
        p.write_bytes(b"NOPE ARC20" + b"\0" * 32)
        assert not BurikoAdapter().can_handle(p)
        assert not BurikoAdapter().can_handle(tmp_path / "missing.arc")

    def test_unpack_filter_and_progress(self, tmp_path):
        from unigal import BurikoAdapter
        from unigal.core.filters import FilterSpec

        p = tmp_path / "a.arc"
        p.write_bytes(_build_arc([("keep.bmp", b"BM"), ("skip.txt", b"xx")]))
        seen: list[int] = []
        result = BurikoAdapter().unpack(
            p, tmp_path / "out",
            filters=FilterSpec(include=["*.bmp"]),
            progress=lambda done, total: seen.append(done),
        )
        assert result.failed == 0
        assert [i.original_name for i in result.items] == ["keep.bmp"]
        assert result.skipped == 1
        assert seen == [1, 2]

    def test_unpack_bad_archive(self, tmp_path):
        from unigal import BurikoAdapter

        p = tmp_path / "bad.arc"
        p.write_bytes(b"BURIKO ARC20" + b"\xff" * 16)
        result = BurikoAdapter().unpack(p, tmp_path / "out")
        assert result.items == []


class TestBurikoAdapter:
    def test_list_and_unpack(self, tmp_path):
        from unigal import BurikoAdapter

        p = tmp_path / "autoload.arc"
        p.write_bytes(_build_arc([("bg/bg001.bmp", b"BM" + b"\0" * 14), ("scn/_bp", b"script")]))
        ad = BurikoAdapter()
        assert ad.can_handle(p)
        assert [e.name for e in ad.list_entries(p)] == ["bg/bg001.bmp", "scn/_bp"]
        result = ad.unpack(p, tmp_path / "out")
        assert result.failed == 0
        assert len(result.items) == 2
        assert result.items[0].path.read_bytes().startswith(b"BM")

    def test_can_handle_rejects_other(self, tmp_path):
        from unigal import BurikoAdapter

        p = tmp_path / "x.arc"
        p.write_bytes(b"NOPE ARC20" + b"\0" * 32)
        assert not BurikoAdapter().can_handle(p)
        assert not BurikoAdapter().can_handle(tmp_path / "missing.arc")

    def test_unpack_filter_and_progress(self, tmp_path):
        from unigal import BurikoAdapter
        from unigal.core.filters import FilterSpec

        p = tmp_path / "a.arc"
        p.write_bytes(_build_arc([("keep.bmp", b"BM"), ("skip.txt", b"xx")]))
        seen: list[int] = []
        result = BurikoAdapter().unpack(
            p, tmp_path / "out",
            filters=FilterSpec(include=["*.bmp"]),
            progress=lambda done, total: seen.append(done),
        )
        assert result.failed == 0
        assert [i.original_name for i in result.items] == ["keep.bmp"]
        assert result.skipped == 1
        assert seen == [1, 2]

    def test_unpack_bad_archive(self, tmp_path):
        from unigal import BurikoAdapter

        p = tmp_path / "bad.arc"
        p.write_bytes(b"BURIKO ARC20" + b"\xff" * 16)
        result = BurikoAdapter().unpack(p, tmp_path / "out")
        assert result.items == []
