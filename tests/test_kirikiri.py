"""Kirikiri XP3 格式解析与适配器测试。"""

import struct
import zlib
from pathlib import Path

import pytest

from unigal.engines.kirikiri import xp3
from unigal.engines.kirikiri.classify import classify
from unigal.core.models import ResourceKind


def _chunk(magic: bytes, data: bytes) -> bytes:
    """构造一个 XP3 索引 chunk。"""
    return magic + struct.pack("<Q", len(data)) + data


def _utf16le(s: str) -> bytes:
    return s.encode("utf-16-le") + b"\x00\x00"


def _build_xp3(files, *, compress_index: bool = True):
    """构造一个未加密 XP3 字节流（真实布局）。

    files: list of (name, content, compressed)

    真实布局::

        magic(11) + u64 索引偏移 + 文件数据 + 索引包装 + chunk 流
        File chunk 内部再嵌 info / segm / adlr / time
    """
    entries = [
        {
            "name": name,
            "content": content,
            "comp_content": (zlib.compress(content) if compressed else content),
            "compressed": compressed,
        }
        for name, content, compressed in files
    ]

    data = bytearray()
    for e in entries:
        e["rel_offset"] = len(data)
        data += e["comp_content"]

    index = bytearray()
    for e in entries:
        name_bytes = _utf16le(e["name"])

        info = struct.pack("<I", 0)
        info += struct.pack("<Q", len(e["content"]))
        info += struct.pack("<Q", len(e["comp_content"]))
        info += struct.pack("<H", len(e["name"]))      # 字符数
        info += name_bytes

        body = _chunk(xp3.CHUNK_INFO, info)

        segm = struct.pack("<I", 1 if e["compressed"] else 0)
        segm += struct.pack("<Q", xp3.HEADER_SIZE + e["rel_offset"])
        segm += struct.pack("<Q", len(e["content"]))
        segm += struct.pack("<Q", len(e["comp_content"]))
        body += _chunk(xp3.CHUNK_SEGM, segm)

        adlr = zlib.adler32(e["content"]) & 0xFFFFFFFF
        body += _chunk(xp3.CHUNK_ADLR, struct.pack("<I", adlr))
        body += _chunk(xp3.CHUNK_TIME, struct.pack("<Q", 0))

        index += _chunk(xp3.CHUNK_FILE, body)

    index_offset = xp3.HEADER_SIZE + len(data)
    if compress_index:
        comp = zlib.compress(bytes(index))
        wrapper = (
            b"\x01"
            + struct.pack("<Q", len(comp))
            + struct.pack("<Q", len(index))
            + comp
        )
    else:
        wrapper = b"\x00" + struct.pack("<Q", len(index)) + bytes(index)

    return xp3.MAGIC + struct.pack("<Q", index_offset) + bytes(data) + wrapper


class TestXp3Parse:
    def test_parse_single(self):
        data = _build_xp3([
            ("image.png", b"hello png", False),
        ])
        entries, data_start = xp3.parse_xp3(data)
        assert len(entries) == 1
        assert entries[0].name == "image.png"
        assert entries[0].orig_size == 9

    def test_parse_compressed(self):
        content = b"x" * 1000
        data = _build_xp3([
            ("evimage/ev001.pimg", content, True),
        ])
        entries, _ = xp3.parse_xp3(data)
        assert len(entries) == 1
        extracted = xp3.extract_entry(data, entries[0])
        assert extracted == content

    def test_parse_multiple(self):
        data = _build_xp3([
            ("a.txt", b"aaa", False),
            ("b.txt", b"bbb", False),
            ("c.txt", b"ccc", True),
        ])
        entries, _ = xp3.parse_xp3(data)
        assert len(entries) == 3
        assert [e.name for e in entries] == ["a.txt", "b.txt", "c.txt"]
        assert xp3.extract_entry(data, entries[2]) == b"ccc"

    def test_parse_xp3v2_kirikiriz(self):
        """KiriKiriZ 的 0x80 是兼容标志，不是加密；真索引在其后 u64。"""
        data = (Path(__file__).parent / "data" / "xp3v2_sample.bin").read_bytes()
        entries, data_start = xp3.parse_xp3(data)
        assert len(entries) == 2
        assert [e.name for e in entries] == ["evimage/ev001.pimg", "a.txt"]
        assert entries[0].orig_size == 500
        assert xp3.extract_entry(data, entries[0]) == b"hello" * 100
        assert xp3.extract_entry(data, entries[1]) == b"abc"
        assert data_start > 0

    def test_xp3v2_rejects_bad_true_offset(self):
        data = bytearray((Path(__file__).parent / "data" / "xp3v2_sample.bin").read_bytes())
        struct.pack_into("<Q", data, 23 + 9, 0xFFFF)  # 破坏真索引偏移
        with pytest.raises(ValueError, match="真索引偏移非法"):
            xp3.parse_xp3(bytes(data))

    def test_is_xp3(self):
        assert xp3.is_xp3(xp3.MAGIC + b"\x00" * 100)
        assert not xp3.is_xp3(b"YPF\x00")


class TestKirikiriClassify:
    def test_event_cg(self):
        assert classify("evimage/ev001.pimg") == ResourceKind.EVENT_CG

    def test_background(self):
        assert classify("bgimage/bg001.tlg") == ResourceKind.BACKGROUND

    def test_character(self):
        assert classify("fgimage/chara_a.tlg") == ResourceKind.CHARACTER

    def test_script_scn(self):
        # .scn 即使目录是 evimage 也归剧本
        assert classify("evimage/story.scn") == ResourceKind.SCRIPT
        assert classify("scenario/a.ks") == ResourceKind.SCRIPT

    def test_audio(self):
        assert classify("voice/v001.ogg") == ResourceKind.AUDIO
        assert classify("bgm/bgm01.ogg") == ResourceKind.AUDIO

    def test_video(self):
        assert classify("video/op.amv") == ResourceKind.VIDEO
