"""RealLive OVK 语音归档测试（全部合成，无本机样本依赖）。"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from unigal import OvkAdapter, default_registry
from unigal.engines.ovk import ovk


def _build_ovk(entries: list[tuple[int, bytes]]) -> bytes:
    """构造 OVK：count + N×16 索引 + OGG 载荷。"""
    count = len(entries)
    data_offset = 4 + count * 16
    idx = bytearray()
    data = bytearray()
    for sound_id, payload in entries:
        idx += struct.pack("<IIII", len(payload), data_offset + len(data), sound_id, 0)
        data += payload
    return struct.pack("<I", count) + bytes(idx) + bytes(data)


class TestOvkParsing:
    def test_parse_and_extract(self):
        blob = _build_ovk([(36, b"OggS" + b"\0" * 12), (170, b"OggS" + b"\0" * 20)])
        arc = ovk.parse_ovk(blob, "z0002")
        assert len(arc.entries) == 2
        assert [e.name for e in arc.entries] == ["z0002#00036.ogg", "z0002#00170.ogg"]
        assert ovk.extract(blob, arc.entries[0]).startswith(b"OggS")

    def test_empty_count_rejected(self):
        with pytest.raises(ovk.OvkError):
            ovk.parse_ovk(struct.pack("<I", 0))

    def test_truncated_index(self):
        with pytest.raises(ovk.OvkError):
            ovk.parse_ovk(struct.pack("<I", 5) + b"\0" * 16)

    def test_bad_offset(self):
        blob = bytearray(_build_ovk([(1, b"OggS")]))
        struct.pack_into("<I", blob, 4 + 4, 99999)  # offset 越界
        with pytest.raises(ovk.OvkError, match="越界"):
            ovk.parse_ovk(bytes(blob))


class TestOvkAdapter:
    def test_registered(self):
        assert "ovk" in {a.engine_id for a in default_registry().all()}

    def test_can_handle(self, tmp_path):
        p = tmp_path / "z0002.ovk"
        p.write_bytes(_build_ovk([(1, b"OggS" + b"\0" * 8)]))
        assert OvkAdapter().can_handle(p)
        other = tmp_path / "x.ovk"
        other.write_bytes(b"NOPE" + b"\0" * 40)
        assert not OvkAdapter().can_handle(other)

    def test_list_and_unpack(self, tmp_path):
        p = tmp_path / "voice.ovk"
        p.write_bytes(_build_ovk([(36, b"OggS" + b"\0" * 8), (37, b"OggS" + b"\0" * 12)]))
        ad = OvkAdapter()
        entries = ad.list_entries(p)
        assert [e.name for e in entries] == ["voice#00036.ogg", "voice#00037.ogg"]
        result = ad.unpack(p, tmp_path / "out")
        assert result.failed == 0
        assert len(result.items) == 2
        assert all(it.path.read_bytes().startswith(b"OggS") for it in result.items)
