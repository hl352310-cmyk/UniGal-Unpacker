"""1.6.0 引擎语义统一的内容级回归测试。

覆盖三类行为变更：默认分类、进度回调（含跳过与失败）、失败计数。
全部使用合成封包，CI 无真实样本时同样运行。
"""

from __future__ import annotations

from types import SimpleNamespace

from test_keypak import _build_pak as _build_keypak
from test_pac_adapter import P, _build_pac
from test_renpy import build_rpa
from unigal.core.models import ResourceKind
from unigal.engines.g00 import G00Adapter
from unigal.engines.keypak import KeyPakAdapter
from unigal.engines.kirikiri import KirikiriAdapter
from unigal.engines.kirikiri import pimg as _pimg
from unigal.engines.pac import PacSignedAdapter
from unigal.engines.renpy import RenPyAdapter
from unigal.engines.renpy import rpa as _rpa


class _DropFirst:
    def keep(self, name):
        return name != "drop.txt"


def test_keypak_classify_default_is_true_and_can_be_disabled(tmp_path):
    src = tmp_path / "in.pak"
    src.write_bytes(_build_keypak([
        ("bgm.ogg", b"audio"),
        ("cg.png", b"image"),
        ("unknown.bin", b"raw"),
    ]))
    out = tmp_path / "out"
    result = KeyPakAdapter().unpack(src, out)

    assert result.output_dir == out
    assert {i.original_name: i.kind for i in result.items} == {
        "bgm.ogg": ResourceKind.AUDIO,
        "cg.png": ResourceKind.EVENT_CG,
        "unknown.bin": ResourceKind.OTHER,
    }

    plain = KeyPakAdapter().unpack(src, tmp_path / "out2", classify=False)
    assert all(i.kind is ResourceKind.OTHER for i in plain.items)


def test_g00_decode_failure_counts_failed_and_ticks(tmp_path):
    src = tmp_path / "bad.g00"
    src.write_bytes(b"not a valid g00 image")
    seen: list[tuple[int, int]] = []

    result = G00Adapter().unpack(
        src, tmp_path / "out", progress=lambda d, t: seen.append((d, t))
    )

    assert result.failed == 1
    assert result.items == []
    assert result.output_dir == tmp_path / "out"
    assert any("G00 解码失败" in w for w in result.warnings)
    assert seen == [(1, 1)]


def test_renpy_extract_failure_counts_failed_and_ticks(tmp_path, monkeypatch):
    src = tmp_path / "in.rpa"
    src.write_bytes(build_rpa([("a.txt", b"hello"), ("b.txt", b"world")]))
    seen: list[tuple[int, int]] = []

    def _flaky(data, entry):
        if entry.name == "b.txt":
            raise ValueError("模拟提取失败")
        return b"hello"

    monkeypatch.setattr(_rpa, "extract_entry", _flaky)
    result = RenPyAdapter().unpack(
        src, tmp_path / "out", progress=lambda d, t: seen.append((d, t))
    )

    assert result.failed == 1
    assert [i.original_name for i in result.items] == ["a.txt"]
    assert any("提取失败 b.txt" in w for w in result.warnings)
    assert seen == [(1, 2), (2, 2)]


def test_pac_progress_ticks_skip_and_failure(tmp_path, monkeypatch):
    src = tmp_path / "in.pac"
    src.write_bytes(_build_pac([
        ("drop.txt", b"a"), ("ok.txt", b"b"), ("bad.txt", b"c"),
    ]))
    seen: list[tuple[int, int]] = []

    def _flaky(data, entry):
        if entry.name == "bad.txt":
            raise ValueError("模拟提取失败")
        return b"b"

    monkeypatch.setattr(P, "extract_entry", _flaky)
    result = PacSignedAdapter().unpack(
        src,
        tmp_path / "out",
        filters=_DropFirst(),
        progress=lambda d, t: seen.append((d, t)),
    )

    assert result.skipped == 1
    assert result.failed == 1
    assert [i.original_name for i in result.items] == ["ok.txt"]
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_kirikiri_pimg_block_failure_counts_failed_and_ticks(tmp_path, monkeypatch):
    src = tmp_path / "bad.pimg"
    src.write_bytes(b"fake pimg")
    seen: list[tuple[int, int]] = []
    bad = SimpleNamespace(
        name="bad_layer", index=0, kind=0, ok=False, error="模拟块损坏"
    )
    monkeypatch.setattr(_pimg, "decode_pimg_all", lambda data: ([bad], None))

    result = KirikiriAdapter().unpack(
        src, tmp_path / "out", progress=lambda d, t: seen.append((d, t))
    )

    assert result.failed == 1
    assert result.items == []
    assert any("模拟块损坏" in w for w in result.warnings)
    assert seen == [(1, 1)]
