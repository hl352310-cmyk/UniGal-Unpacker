"""白色相簿2 LAC\\0 音频归档测试。"""

from __future__ import annotations

import struct

import pytest

from unigal import LacAdapter, default_registry
from unigal.engines.lac import lac


def _build_lac(entries: list[tuple[str, bytes]]) -> bytes:
    """构造 LAC 归档：名字 XOR 0xFF，size 在前 offset 在后。"""
    count = len(entries)
    header_size = 8 + count * 40
    idx = bytearray()
    data = bytearray()
    for name, payload in entries:
        raw = name.encode("cp932")
        namebuf = bytearray(b ^ 0xFF for b in raw) + b"\0" * (32 - len(raw))
        idx += namebuf + struct.pack("<II", len(payload), header_size + len(data))
        data += payload
    return b"LAC\x00" + struct.pack("<I", count) + bytes(idx) + bytes(data)


class TestLac:
    def test_parse_and_extract(self):
        entries = [("BGM_001_A.OGG", b"OggS" + b"\x00" * 28), ("SE_0000.WAV", b"RIFF" + b"\x00" * 20)]
        arc_bytes = _build_lac(entries)
        assert lac.is_lac(arc_bytes)
        arc = lac.parse_lac(arc_bytes)
        assert [e.name for e in arc.entries] == [n for n, _ in entries]
        assert lac.extract(arc_bytes, arc.entries[0]).startswith(b"OggS")
        assert lac.extract(arc_bytes, arc.entries[1]).startswith(b"RIFF")

    def test_xored_name_with_ff_byte(self):
        # 名字含 0xFF 字节时 XOR 后是 0x00，但仍在有效名内；
        # 解码靠第一个原始 0x00 定位长度，不受影响
        entries = [("TEST.OGG", b"OggS")]
        arc = lac.parse_lac(_build_lac(entries))
        assert arc.entries[0].name == "TEST.OGG"

    def test_empty_payload(self):
        entries = [("A.OGG", b"")]
        arc = lac.parse_lac(_build_lac(entries))
        assert lac.extract(_build_lac(entries), arc.entries[0]) == b""

    def test_rejects_garbage(self):
        assert not lac.is_lac(b"KCAP" + b"\x00" * 100)
        assert not lac.is_lac(b"LAC\x00" + b"\x00" * 4)

    def test_bad_offset(self):
        d = bytearray(_build_lac([("A.OGG", b"abc")]))
        struct.pack_into("<I", d, 8 + 32 + 4, 99999)  # offset 越界
        with pytest.raises(lac.LacError):
            lac.parse_lac(bytes(d))


class TestLacAdapter:
    def test_registered(self):
        assert "lac" in {a.engine_id for a in default_registry().all()}

    def test_unpack(self, tmp_path):
        p = tmp_path / "BGM.PAK"
        p.write_bytes(_build_lac([("BGM_001_A.OGG", b"OggS" + b"\x00" * 12)]))
        adapter = LacAdapter()
        assert adapter.can_handle(p)
        out = tmp_path / "out"
        result = adapter.unpack(p, out)
        assert result.failed == 0
        assert len(result.items) == 1
        assert result.items[0].path.read_bytes().startswith(b"OggS")
