"""pimg 解码后清理原始文件的行为测试。

XP3 内的 .pimg 是 PSB 私有图片容器；解码成 PNG 后原始 pimg 用户打不开，
应当删除。但若有块解码失败，必须保留原文件避免数据丢失。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from unigal.core.models import UnpackResult
from unigal.engines.kirikiri import KirikiriAdapter
from unigal.engines.kirikiri import pimg as _pimg
from unigal.engines.kirikiri.psb import PsbFormatError


class _FakeImage:
    def __init__(self, ok: bool, name: str = "chunk"):
        self.ok = ok
        self.name = name
        self.index = 0
        self.kind = "png"
        self.png = b"\x89PNG\r\n\x1a\n" if ok else None
        self.error = "模拟失败" if not ok else None


class _FakeResult:
    def __init__(self):
        self.warnings: list[str] = []


def test_all_chunks_ok_removes_original(tmp_path: Path, monkeypatch):
    original = tmp_path / "ui.pimg"
    original.write_bytes(b"PSB\x00fake")

    monkeypatch.setattr(
        _pimg, "decode_pimg", lambda content: [_FakeImage(True, "a"),
                                               _FakeImage(True, "b")]
    )
    result = _FakeResult()
    written = KirikiriAdapter._try_decode_pimg(
        original.read_bytes(), original, result
    )
    assert len(written) == 2
    assert not original.exists(), "全块成功时应删除原始 pimg"
    assert all(p.exists() for p in written)
    assert not result.warnings


def test_partial_failure_keeps_original(tmp_path: Path, monkeypatch):
    original = tmp_path / "ui.pimg"
    original.write_bytes(b"PSB\x00fake")

    monkeypatch.setattr(
        _pimg, "decode_pimg", lambda content: [_FakeImage(True, "a"),
                                               _FakeImage(False, "b")]
    )
    result = _FakeResult()
    written = KirikiriAdapter._try_decode_pimg(
        original.read_bytes(), original, result
    )
    assert len(written) == 1
    assert original.exists(), "有块失败时必须保留原始 pimg 防丢数据"
    assert len(result.warnings) == 1


def test_parse_failure_keeps_original(tmp_path: Path, monkeypatch):
    original = tmp_path / "ui.pimg"
    original.write_bytes(b"PSB\x00fake")

    def boom(content):
        raise PsbFormatError("模拟解析失败")

    monkeypatch.setattr(_pimg, "decode_pimg", boom)
    result = _FakeResult()
    written = KirikiriAdapter._try_decode_pimg(
        original.read_bytes(), original, result
    )
    assert written == []
    assert original.exists()
    assert result.warnings


def test_empty_pimg_keeps_original(tmp_path: Path, monkeypatch):
    original = tmp_path / "ui.pimg"
    original.write_bytes(b"PSB\x00fake")
    monkeypatch.setattr(_pimg, "decode_pimg", lambda content: [])
    result = _FakeResult()
    written = KirikiriAdapter._try_decode_pimg(
        original.read_bytes(), original, result
    )
    assert written == []
    assert original.exists()
