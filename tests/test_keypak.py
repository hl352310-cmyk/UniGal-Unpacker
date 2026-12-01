"""Key 社 PAK 归档解析测试。"""

from __future__ import annotations

import struct

import pytest

from unigal import KeyPakAdapter, default_registry
from unigal.engines.keypak import keypak


def _build_pak(entries: list[tuple[str, bytes]], block_size: int = 4) -> bytes:
    # 名字区（NULL 分隔）+ 对齐
    names = b"".join(n.encode("utf-8") + b"\0" for n, _ in entries)
    names_offset = 0x2C + len(entries) * 8  # 紧接索引之后
    idx_size = len(entries) * 8
    data_offset = (names_offset + len(names) + 3) & ~3
    first_block = data_offset // block_size

    head = bytearray(data_offset)
    struct.pack_into("<II", head, 0, data_offset, len(entries))
    struct.pack_into("<I", head, 0x0C, block_size)
    head[0x1C:0x20] = b"\x01\x06\x0a\x08"
    head[0x21] = 2  # 带名字表
    struct.pack_into("<I", head, 0x2C - 4, names_offset)
    struct.pack_into("<I", head, 0x2C, first_block)
    head[names_offset:names_offset + len(names)] = names

    # 条目数据从 data_offset 起按 block_size 对齐存放
    body = bytearray()
    offsets = []
    for _, content in entries:
        offsets.append(data_offset + len(body))
        body += content
        while (data_offset + len(body)) % block_size:
            body += b"\0"
    for i, (_, content) in enumerate(entries):
        struct.pack_into("<II", head, 0x2C + i * 8, offsets[i] // block_size, len(content))
    return bytes(head) + bytes(body)


class TestKeyPak:
    def test_parse_and_extract(self):
        entries = [("a.txt", b"hello"), ("b.bin", b"\x00\x01\x02")]
        arc_bytes = _build_pak(entries)
        assert keypak.is_keypak(arc_bytes)
        arc = keypak.parse_keypak(arc_bytes)
        assert [e.name for e in arc.entries] == ["a.txt", "b.bin"]
        assert keypak.extract(arc_bytes, arc.entries[0]) == b"hello"
        assert keypak.extract(arc_bytes, arc.entries[1]) == b"\x00\x01\x02"

    def test_no_names(self):
        # flags 不含 bit1 时用 00000 / 00001 命名
        data = bytearray(_build_pak([("x", b"abc")]))
        data[0x21] = 0
        arc = keypak.parse_keypak(bytes(data))
        assert arc.entries[0].name == "00000"

    def test_rejects_garbage(self):
        assert not keypak.is_keypak(b"KCAP" + b"\x00" * 100)
        assert not keypak.is_keypak(b"\x00" * 20)


class TestKeyPakAdapter:
    def test_registered(self):
        assert "keypak" in {a.engine_id for a in default_registry().all()}
        assert hasattr(__import__("unigal"), "KeyPakAdapter")

    def test_unpack(self, tmp_path):
        p = tmp_path / "test.PAK"
        p.write_bytes(_build_pak([("sprite.bin", b"PNG DATA")]))
        adapter = KeyPakAdapter()
        assert adapter.can_handle(p)
        out = tmp_path / "out"
        result = adapter.unpack(p, out)
        assert result.failed == 0
        assert len(result.items) == 1
        assert result.items[0].path.read_bytes() == b"PNG DATA"
