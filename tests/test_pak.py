"""KCAP PAK 解析、LZSS 解压、适配器与分类测试。"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from unigal import Orchestrator, PakAdapter, default_registry
from unigal.core.models import ResourceKind
from unigal.engines.pak import pak
from unigal.engines.pak.classify import classify


def build_pak(files: list[tuple[str, bytes]], *, compressed: bool = False) -> bytes:
    """构造最小 KCAP 归档。

    索引 44B: flag(4) + name(24) + crc(4) + unknown(4) + offset(4) + length(4)
    """
    count = len(files)
    index_end = 16 + count * 44
    data = bytearray()
    records = bytearray()
    offset = index_end

    for name, content in files:
        name_bytes = name.encode("cp932")[:23]
        name_field = name_bytes + b"\x00" * (24 - len(name_bytes))
        if compressed:
            # 压缩头 = packed_size + original_size，后面是 LZSS 流（测试用空流）
            payload = struct.pack("<II", 8 + len(content), len(content)) + content
        else:
            payload = content
        records += struct.pack("<I", 1 if compressed else 0) + name_field
        records += struct.pack("<IIII", 0, 0, offset, len(payload))
        data += payload
        offset += len(payload)

    header = struct.pack("<4sIII", b"KCAP", 0x46136B56, count, count)
    return bytes(header + records + data)


class TestPakParsing:
    def test_basic_parse(self):
        data = build_pak([("bg000.tga", b"TGA-DATA"), ("bg001.tga", b"MORE")])
        arc = pak.parse_pak(data)
        assert len(arc.entries) == 2
        assert arc.entries[0].name == "bg000.tga"
        assert arc.entries[0].packed_size == 8
        assert not arc.entries[0].compressed
        assert arc.entries[1].offset == 16 + 2 * 44 + 8

    def test_extract_uncompressed(self):
        first = b"TGA-DATA"
        data = build_pak([("a.tga", first), ("b.tga", b"xxxx")])
        arc = pak.parse_pak(data)
        assert pak.extract_entry(data, arc.entries[0]) == first

    def test_bad_magic(self):
        with pytest.raises(pak.PakError):
            pak.parse_pak(b"NOPE" + b"\x00" * 40)

    def test_too_short(self):
        with pytest.raises(pak.PakError):
            pak.parse_pak(b"KCAP")

    def test_shiftjis_name(self):
        """Shift-JIS 名字用 cp932 解码。"""
        data = bytearray(build_pak([("a.tga", b"xx")]))
        sjis = "キャラ".encode("cp932")
        data[20:20 + len(sjis)] = sjis
        arc = pak.parse_pak(bytes(data))
        assert "キャラ" in arc.entries[0].name

    def test_corrupt_flag_skipped(self):
        """损坏的尾部目录项（flag 非 0/1）应跳过。"""
        data = bytearray(build_pak([("a.tga", b"xx"), ("b.tga", b"yy")]))
        struct.pack_into("<I", data, 16 + 44, 0xDEADBEEF)  # 第二条 flag
        arc = pak.parse_pak(bytes(data))
        assert len(arc.entries) == 1
        assert arc.entries[0].name == "a.tga"

    def test_zero_length_skipped(self):
        data = bytearray(build_pak([("a.tga", b"xx")]))
        struct.pack_into("<I", data, 16 + 40, 0)  # 第一条 length=0
        with pytest.raises(pak.PakError):
            pak.parse_pak(bytes(data))

    def test_out_of_bounds_offset_skipped(self):
        data = bytearray(build_pak([("a.tga", b"xx")]))
        struct.pack_into("<I", data, 16 + 36, 999999)  # offset 越界
        with pytest.raises(pak.PakError):
            pak.parse_pak(bytes(data))

    def test_compressed_entry(self):
        """压缩条目解析出正确的 original_size。"""
        data = build_pak([("a.tga", b"ABC")], compressed=True)
        arc = pak.parse_pak(data)
        assert len(arc.entries) == 1
        assert arc.entries[0].compressed
        assert arc.entries[0].original_size == 3
        assert arc.entries[0].packed_size == 11

    def test_compressed_header_length_includes_8(self):
        """白色相簿2 变体：packed_hdr = length - 8（length 含压缩头）。"""
        data = bytearray(build_pak([("a.tga", b"ABC")], compressed=True))
        # 生成器 packed_hdr = len(payload) = length；改为 length-8 模拟变体
        entry_off = 16 + 44
        length = struct.unpack_from("<I", data, 16 + 40)[0]
        struct.pack_into("<I", data, entry_off, length - 8)
        arc = pak.parse_pak(bytes(data))
        assert len(arc.entries) == 1
        assert arc.entries[0].compressed

    def test_compressed_bad_header_skipped(self):
        data = bytearray(build_pak([("a.tga", b"ABC")], compressed=True))
        # 压缩头第一个 u32 改成错误值
        off = struct.unpack_from("<I", data, 16 + 36)[0]
        struct.pack_into("<I", data, off, 999)
        with pytest.raises(pak.PakError):
            pak.parse_pak(bytes(data))


class TestLzss:
    def test_all_literals(self):
        """flag 全 1 = 全字面量。"""
        payload = bytes([0xFF, ord("A"), ord("B"), ord("C")])
        assert pak.decompress_lzss(payload, 3) == b"ABC"

    def test_backref(self):
        """flag 0 + backref：从 buffer 位置 0 复制 3 字节。"""
        # 先写 3 个字面量 A B C，再 backref src=0, count=0 -> 复制 3 字节
        # backref: b0=0(src高8), b1=0x03(src低4=0, len_nibble=0 -> +3)
        # flag 低 3 位=1(字面量 ABC)，第 4 位=0(backref)
        payload = bytes([0x07, 0x41, 0x42, 0x43, 0x00, 0x00])
        assert pak.decompress_lzss(payload, 6) == b"ABCABC"

    def test_length_mismatch(self):
        with pytest.raises(pak.PakDecompressError):
            pak.decompress_lzss(bytes([0xFF, 0x41]), 5)


class TestPakAdapter:
    def test_can_handle(self, tmp_path: Path):
        p = tmp_path / "test.pak"
        p.write_bytes(build_pak([("a.tga", b"xx")]))
        assert PakAdapter().can_handle(p) is True

    def test_can_handle_rejects_other(self, tmp_path: Path):
        p = tmp_path / "test.pak"
        p.write_bytes(b"LAC\x00" + b"\x00" * 40)
        assert PakAdapter().can_handle(p) is False

    def test_unpack(self, tmp_path: Path):
        p = tmp_path / "arc.pak"
        p.write_bytes(build_pak([("bg/a.tga", b"TGADATA")]))
        out = tmp_path / "out"
        r = Orchestrator(default_registry()).unpack(p, out)
        assert r.engine_name == "KCAP PAK"
        assert r.total == 1
        assert (out / "bg" / "a.tga").read_bytes() == b"TGADATA"

    def test_list_entries(self, tmp_path: Path):
        p = tmp_path / "arc.pak"
        p.write_bytes(build_pak([("a.tga", b"hello")]))
        entries = PakAdapter().list_entries(p)
        assert len(entries) == 1
        assert entries[0].name == "a.tga"
        assert entries[0].size == 5

    def test_list_entries_bad_index(self, tmp_path: Path):
        p = tmp_path / "bad.pak"
        p.write_bytes(b"KCAP" + b"\x00" * 20)
        with pytest.raises(ValueError):
            PakAdapter().list_entries(p)

    def test_unpack_bad_archive(self, tmp_path: Path):
        p = tmp_path / "bad.pak"
        p.write_bytes(b"KCAP" + b"\x00" * 20)
        out = tmp_path / "out"
        r = Orchestrator(default_registry()).unpack(p, out)
        assert r.total == 0
        assert any("KCAP" in w for w in r.warnings)

    def test_unpack_with_filter(self, tmp_path: Path):
        p = tmp_path / "arc.pak"
        p.write_bytes(build_pak([("keep.tga", b"AAAA"), ("skip.ogg", b"BBBB")]))
        out = tmp_path / "out"
        from unigal.core.filters import FilterSpec
        r = PakAdapter().unpack(p, out, filters=FilterSpec(include=["*.tga"]))
        assert r.total == 1
        assert r.skipped == 1
        assert (out / "keep.tga").exists()

    def test_unpack_no_classify(self, tmp_path: Path):
        p = tmp_path / "arc.pak"
        p.write_bytes(build_pak([("B000.tga", b"AAAA")]))
        out = tmp_path / "out"
        r = PakAdapter().unpack(p, out, classify=False)
        assert r.items[0].kind is ResourceKind.OTHER


class TestPakClassify:
    @pytest.mark.parametrize("path,kind", [
        ("B000000.tga", ResourceKind.BACKGROUND),
        ("bg001.tga", ResourceKind.BACKGROUND),
        ("ev001.tga", ResourceKind.EVENT_CG),
        ("aco001001.tga", ResourceKind.CHARACTER),
        ("bgm01.ogg", ResourceKind.AUDIO),
        ("seen.txt", ResourceKind.SCRIPT),
        ("movie.amp", ResourceKind.VIDEO),
    ])
    def test_classify(self, path, kind):
        assert classify(path) is kind


class TestPakParsingErrorRecovery:
    """索引损坏时的降级行为：跳过坏条目而不是整包失败。"""

    def test_truncated_record_breaks_loop(self):
        """count 声明多于实际记录时，末尾截断的记录直接放弃。"""
        data = bytearray(build_pak([("a.tga", b"xx")]))
        struct.pack_into("<I", data, 12, 2)        # 谎报 count=2
        arc = pak.parse_pak(bytes(data))
        assert [e.name for e in arc.entries] == ["a.tga"]

    def test_empty_name_skipped(self):
        """名字字段全 0 的条目无法落盘，必须跳过。"""
        data = build_pak([("", b"xx"), ("b.tga", b"yy")])
        arc = pak.parse_pak(data)
        assert [e.name for e in arc.entries] == ["b.tga"]

    def test_non_cp932_name_falls_back_to_gbk(self):
        """cp932 解不出来的名字走 gbk + replace 兜底，不能抛异常。"""
        data = bytearray(build_pak([("a.tga", b"xx")]))
        data[20:24] = b"\x81\x20\x85\x40"        # cp932 非法多字节序列
        arc = pak.parse_pak(bytes(data))
        assert len(arc.entries) == 1
        assert arc.entries[0].name          # 有名字（替换字符也算）

    def test_compressed_entry_with_short_length_skipped(self):
        """压缩条目长度不足 8 字节（放不下压缩头）时跳过。"""
        data = bytearray(build_pak([("a.tga", b"AB"), ("b.tga", b"CD")],
                                   compressed=True))
        struct.pack_into("<I", data, 16 + 40, 4)   # 第一条 length=4
        arc = pak.parse_pak(bytes(data))
        assert [e.name for e in arc.entries] == ["b.tga"]


class TestLzssPurePython:
    """``_decompress_lzss_py`` 是 numba 缺失时的参考实现，必须独立可测。"""

    def test_all_literals(self):
        payload = bytes([0xFF, ord("A"), ord("B"), ord("C")])
        assert pak._decompress_lzss_py(payload, 3) == b"ABC"

    def test_backref(self):
        payload = bytes([0x07, 0x41, 0x42, 0x43, 0x00, 0x00])
        assert pak._decompress_lzss_py(payload, 6) == b"ABCABC"

    def test_reloads_flag_byte_every_8_items(self):
        payload = bytearray()
        text = b"0123456789"
        for i in range(0, len(text), 8):
            chunk = text[i:i + 8]
            payload.append((1 << len(chunk)) - 1)
            payload += chunk
        assert pak._decompress_lzss_py(bytes(payload), 10) == text

    def test_truncated_literal_raises(self):
        # flag 说下一位是字面量，但流已经到底
        with pytest.raises(pak.PakDecompressError, match="长度不符"):
            pak._decompress_lzss_py(bytes([0x01]), 1)

    def test_truncated_backref_raises(self):
        # flag 说下一位是 backref，但只剩 0 字节
        with pytest.raises(pak.PakDecompressError, match="长度不符"):
            pak._decompress_lzss_py(bytes([0x00]), 1)

    def test_dispatch_without_numba(self, monkeypatch):
        """环境没有 numba 时 `decompress_lzss` 走纯 Python 路径。"""
        monkeypatch.setattr(pak, "_HAS_NUMBA", False)
        payload = bytes([0xFF, ord("A"), ord("B")])
        assert pak.decompress_lzss(payload, 2) == b"AB"


class TestExtractFallback:
    def test_corrupt_compressed_entry_returns_raw(self):
        """压缩条目解压失败时回退原始字节，避免单条坏数据丢文件。"""
        data = build_pak([("a.tga", b"ABC")], compressed=True)
        arc = pak.parse_pak(data)
        entry = arc.entries[0]
        assert entry.compressed
        # 压缩头声明的原始大小与实际 LZSS 流不符 → 解压必然失败
        broken = struct.unpack("<II", data[entry.offset:entry.offset + 8])
        assert broken[1] == 3
        raw = pak.extract_entry(data, entry)
        assert raw == data[entry.offset:entry.offset + entry.packed_size]

    def test_decompress_false_returns_stored_bytes(self):
        data = build_pak([("a.tga", b"ABC")], compressed=True)
        entry = pak.parse_pak(data).entries[0]
        raw = pak.extract_entry(data, entry, decompress=False)
        assert raw == data[entry.offset:entry.offset + entry.packed_size]
