"""Kirikiri XP3 格式解析与适配器测试。"""

import struct
import zlib

from unigal.engines.kirikiri import xp3
from unigal.engines.kirikiri.classify import classify
from unigal.core.models import ResourceKind


def _chunk(magic: bytes, data: bytes) -> bytes:
    """构造一个 XP3 索引 chunk。"""
    return magic + struct.pack("<Q", len(data)) + data


def _utf16le(s: str) -> bytes:
    return s.encode("utf-16-le") + b"\x00\x00"


def _build_xp3(files):
    """构造一个未加密 XP3 字节流。

    files: list of (name, content, compressed)

    采用迭代收敛法：offset 影响索引字节，索引字节又影响压缩长度，
    进而影响数据区起始 offset。迭代直到稳定（通常 2-3 轮收敛）。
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

    # 预计算每个文件在数据区内的相对偏移（数据区内部不受外部 offset 影响）
    data = bytearray()
    for e in entries:
        e["rel_offset"] = len(data)
        data += e["comp_content"]

    def build_index(data_start: int) -> bytes:
        index = bytearray()
        for e in entries:
            name_bytes = _utf16le(e["name"])
            index += _chunk(xp3.CHUNK_FILE, name_bytes)

            info_data = struct.pack("<I", 0)
            info_data += struct.pack("<Q", len(e["content"]))
            info_data += struct.pack("<Q", len(e["comp_content"]))
            info_data += name_bytes
            index += _chunk(xp3.CHUNK_INFO, info_data)

            segm_data = struct.pack("<I", 1 if e["compressed"] else 0)
            segm_data += struct.pack("<Q", data_start + e["rel_offset"])
            segm_data += struct.pack("<Q", len(e["content"]))
            segm_data += struct.pack("<Q", len(e["comp_content"]))
            index += _chunk(xp3.CHUNK_SEGM, segm_data)

            adlr = zlib.adler32(e["content"]) & 0xFFFFFFFF
            index += _chunk(xp3.CHUNK_ADLR, struct.pack("<I", adlr))
            index += _chunk(xp3.CHUNK_TIME, struct.pack("<Q", 0))
        return bytes(index)

    # 迭代收敛
    data_start = 16  # 8(magic) + 8(index_size字段)
    for _ in range(10):
        index = build_index(data_start)
        index_comp = zlib.compress(index)
        new_start = 16 + len(index_comp)
        if new_start == data_start:
            break
        data_start = new_start

    header = bytearray()
    header += xp3.MAGIC
    header += struct.pack("<Q", len(index_comp))
    header += index_comp

    return bytes(header) + bytes(data)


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
