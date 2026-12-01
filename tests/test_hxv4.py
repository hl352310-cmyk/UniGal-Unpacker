"""HXV4 加密检测测试。"""

from __future__ import annotations

import struct
import zlib

from unigal.engines.kirikiri import hxv4


def _xp3v2_with_index(index: bytes) -> bytes:
    head = b"XP3\r\n \n\x1a\x8b\x67\x01" + struct.pack("<Q", 23) + struct.pack("<I", 1)
    fake = b"\x80" + struct.pack("<Q", 0)
    true_off = len(head) + 17
    comp = zlib.compress(index)
    true = b"\x01" + struct.pack("<Q", len(comp)) + struct.pack("<Q", len(index)) + comp
    return head + fake + struct.pack("<Q", true_off) + true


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
