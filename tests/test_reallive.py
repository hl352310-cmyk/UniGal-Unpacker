"""RealLive NSA 封包解析、适配器与分类测试。

用手工构造的最小 NSA 归档验证格式规则；真实游戏的 arc*.nsa
体积太大，不进单元测试，但解析规则与它们逐字节一致。
"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from unigal import default_registry
from unigal.core.models import ResourceKind
from unigal.core.orchestrator import Orchestrator
from unigal.engines.reallive import RealLiveAdapter
from unigal.engines.reallive import nsa
from unigal.engines.reallive.classify import classify


def build_nsa(files: list[tuple[str, bytes]], *, endian: str = "big") -> bytes:
    """构造一个最小 NSA 归档。

    布局::

        u16 count (BE) + u8 flag + u8 key
        [name(null) + ctype(1) + offset(u32 BE) + packed(u32 BE) + original(u32 BE)] * count
        data...
    """
    header = bytearray()
    header += len(files).to_bytes(2, endian)
    header += bytes([0x00, 0x01])  # flag + key

    # 先算名字表长度
    name_table = bytearray()
    for name, _ in files:
        name_table += name.encode("ascii") + b"\x00"
        name_table += b"\x00"  # ctype
        name_table += b"\x00" * 12  # offset/packed/original 占位

    data_start = len(header) + len(name_table)
    data = bytearray()
    entries = bytearray()
    cursor = 0
    for name, content in files:
        entries += name.encode("ascii") + b"\x00"
        entries += bytes([0])  # ctype = 无压缩
        entries += struct.pack(">III", cursor, len(content), len(content))
        data += content
        cursor += len(content)

    assert len(data_start.to_bytes(4, "big")) == 4
    return bytes(header + entries + data)


class TestNsaParsing:
    def test_basic_parse(self):
        data = build_nsa([
            ("bg/bg001.g00", b"G00\x00fake image data"),
            ("bgm/bgm01.ogg", b"OggSfake audio data"),
        ])
        arc = nsa.parse_nsa(data)
        assert arc.count == 2
        assert len(arc.entries) == 2
        assert arc.entries[0].name == "bg/bg001.g00"
        assert arc.entries[0].size == len(b"G00\x00fake image data")
        assert arc.entries[1].name == "bgm/bgm01.ogg"

    def test_extract_content(self):
        first = b"G00\x00fake image data"
        second = b"OggSfake audio data"
        data = build_nsa([
            ("bg/bg001.g00", first),
            ("bgm/bgm01.ogg", second),
        ])
        arc = nsa.parse_nsa(data)
        assert nsa.extract_entry(data, arc, arc.entries[0]) == first
        assert nsa.extract_entry(data, arc, arc.entries[1]) == second

    def test_offsets_are_relative_to_data_start(self):
        data = build_nsa([("a.txt", b"hello"), ("b.txt", b"world!")])
        arc = nsa.parse_nsa(data)
        assert arc.entries[0].offset == 0
        assert arc.entries[1].offset == 5
        assert nsa.entry_offset(arc, arc.entries[0]) == arc.names_end

    def test_little_endian_count(self):
        data = build_nsa([("a.txt", b"x")], endian="little")
        arc = nsa.parse_nsa(data)
        assert arc.count == 1
        assert len(arc.entries) == 1

    def test_too_short(self):
        with pytest.raises(nsa.NsaError):
            nsa.parse_nsa(b"\x01\x00")


class TestNsaAdapter:
    def test_can_handle(self, tmp_path: Path):
        p = tmp_path / "arc.nsa"
        p.write_bytes(build_nsa([("a.txt", b"x")]))
        adapter = RealLiveAdapter()
        assert adapter.can_handle(p) is True

    def test_can_handle_rejects_other(self, tmp_path: Path):
        p = tmp_path / "data.xp3"
        p.write_bytes(b"XP3\r\n \n\x1a\x8b\x67\x01" + b"\x00" * 32)
        assert RealLiveAdapter().can_handle(p) is False

    def test_unpack_writes_files(self, tmp_path: Path):
        p = tmp_path / "arc.nsa"
        p.write_bytes(build_nsa([
            ("bg/bg001.g00", b"G00DATA"),
            ("bgm/bgm01.ogg", b"OggSDATA"),
        ]))
        out = tmp_path / "out"
        orch = Orchestrator(default_registry())
        result = orch.unpack(p, out)

        assert result.engine_name == "RealLive"
        assert result.total == 2
        assert result.failed == 0
        assert (out / "bg" / "bg001.g00").read_bytes() == b"G00DATA"
        assert (out / "bgm" / "bgm01.ogg").read_bytes() == b"OggSDATA"

    def test_list_entries(self, tmp_path: Path):
        p = tmp_path / "arc.nsa"
        p.write_bytes(build_nsa([("a.txt", b"hello")]))
        entries = RealLiveAdapter().list_entries(p)
        assert len(entries) == 1
        assert entries[0].name == "a.txt"
        assert entries[0].size == 5


class TestNsaClassify:
    @pytest.mark.parametrize("path,kind", [
        ("bg/bg001.g00", ResourceKind.BACKGROUND),
        ("cg/ev001a.g00", ResourceKind.EVENT_CG),
        ("char/s01a.g00", ResourceKind.CHARACTER),
        ("bgm/bgm01.ogg", ResourceKind.AUDIO),
        ("voice/voiced/v001.ogg", ResourceKind.AUDIO),
        ("seen.txt", ResourceKind.SCRIPT),
        ("gui/button.png", ResourceKind.SYSTEM_UI),
        # 图片扩展名的文件名前缀分支（无目录提示时）
        ("ev001.g00", ResourceKind.EVENT_CG),
        ("cg005a.png", ResourceKind.EVENT_CG),
        ("bg002.g00", ResourceKind.BACKGROUND),
        ("hak001.png", ResourceKind.BACKGROUND),
        ("s01a.g00", ResourceKind.CHARACTER),
        ("ch002.png", ResourceKind.CHARACTER),
        ("st003.webp", ResourceKind.CHARACTER),
        ("random.jpg", ResourceKind.MISC),
        # 目录名提示分支
        ("bg/img.g00", ResourceKind.BACKGROUND),
        ("cg/img.g00", ResourceKind.EVENT_CG),
        # 默认兜底
        ("unknown.xyz", ResourceKind.OTHER),
    ])
    def test_classify(self, path, kind):
        assert classify(path) is kind
