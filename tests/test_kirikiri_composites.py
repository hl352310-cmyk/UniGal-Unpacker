"""``_write_composites`` 派生落盘的安全与内容级回归。

分层合成图的组名来自 PSB 值树里的块名（不可信），历史上直接拼进
``output_dir / name``，遇到含 ``/`` / ``..`` 的块名可能越界写盘或
在 Windows 上失败。本组测试锁死清洗后的落盘语义，同时验证合法组名
与 1.5.0 逐位一致、合成出的 PNG 可被标准解码器打开。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from unigal.core.models import UnpackResult
from unigal.engines.kirikiri import KirikiriAdapter
from unigal.engines.kirikiri import classify as _classify
from unigal.engines.kirikiri.pimg import PimgLayer, PimgLayout
from unigal.engines.kirikiri.tlg import TlgImage


def _solid(width: int, height: int, rgba: tuple[int, int, int, int]) -> TlgImage:
    return TlgImage(width, height, bytes(rgba) * (width * height))


def _layout(*chunk_names: str) -> PimgLayout:
    """每个 chunk_name 一个满画布图层 → render_sets 以它为组名各出一张图。"""
    layers = [
        PimgLayer(index=i, chunk_name=name, image=_solid(2, 2, (10 + i, 20, 30, 255)))
        for i, name in enumerate(chunk_names)
    ]
    return PimgLayout(2, 2, layers)


def _compose(tmp_path: Path, layout: PimgLayout, *, archive="ev.xp3", **kwargs):
    out = tmp_path / "out"
    result = UnpackResult(archive_path=Path(archive), engine_name="kirikiri")
    KirikiriAdapter()._write_composites(
        Path(archive), out, result, classify=True, layout=layout, **kwargs
    )
    return out, result


class TestCompositeNames:
    def test_legal_group_name_unchanged(self, tmp_path):
        out, result = _compose(tmp_path, _layout("ev204_a", "ev204_b"))

        assert len(result.items) == 2
        item = result.items[0]
        assert item.original_name == "ev_composed_ev204_a.png"
        assert item.path == out / "ev_composed_ev204_a.png"
        assert item.path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        assert item.kind is _classify.classify(item.original_name)
        assert item.metadata["composed"] is True
        assert item.metadata["canvas"] == [2, 2]
        assert result.items[1].original_name == "ev_composed_ev204_b.png"
        assert result.warnings == []

    def test_single_group_has_no_suffix(self, tmp_path):
        # 只有一个版本时不带组名后缀（历史行为）
        _, result = _compose(tmp_path, _layout("anything"))
        assert result.items[0].original_name == "ev_composed.png"

    @pytest.mark.parametrize(
        "group",
        [
            "../../escape",
            "@cursor/lay",
            "a\\..\\..\\escape",
            "..",
            "CON",
            "bad<name>?",
        ],
    )
    def test_malicious_group_cannot_escape_output_dir(self, tmp_path, group):
        out, result = _compose(tmp_path, _layout(group))

        assert len(result.items) == 1
        item = result.items[0]
        resolved = item.path.resolve()
        assert out.resolve() in resolved.parents
        assert item.original_name == item.path.name
        assert item.path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        assert not (tmp_path / "escape.png").exists()
        assert result.warnings == []

    def test_malicious_archive_stem_is_sanitized(self, tmp_path):
        out, result = _compose(tmp_path, _layout("base"), archive="../../evil.xp3")

        assert len(result.items) == 1
        assert out.resolve() in result.items[0].path.resolve().parents
        assert result.items[0].original_name == "evil_composed.png"

    def test_colliding_group_names_do_not_overwrite(self, tmp_path):
        # "a/b" 与 "a\b" 清洗后都变成 "a_b"，不能静默覆盖
        out, result = _compose(tmp_path, _layout("a/b", "a\\b"))

        assert len(result.items) == 2
        assert len({i.path for i in result.items}) == 2
        assert [i.original_name for i in result.items] == [
            "ev_composed_a_b.png",
            "ev_composed_a_b(1).png",
        ]
        for item in result.items:
            assert item.path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    def test_debug_layers_and_boxes_use_sanitized_names(self, tmp_path):
        out, result = _compose(
            tmp_path, _layout("../../evil", "normal"),
            debug_layers=True, debug_boxes=True,
        )

        assert result.layers_debug is not None
        debug_json = out / "ev_layers.json"
        assert debug_json.exists()
        assert isinstance(json.loads(debug_json.read_text(encoding="utf-8")), list)
        # 分隔符替换为 "_" 后不再有路径语义；与 _try_decode_pimg 的清洗规则一致
        debug_png = out / "ev_debug_.._.._evil.png"
        assert debug_png.exists()
        assert debug_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        assert (out / "ev_debug_normal.png").exists()
        assert all(out.resolve() in i.path.resolve().parents for i in result.items)

    def test_creates_output_dir_when_no_entries_written(self, tmp_path):
        out = tmp_path / "not_yet_created"
        result = UnpackResult(archive_path=Path("ev.xp3"), engine_name="kirikiri")
        KirikiriAdapter()._write_composites(
            Path("ev.xp3"), out, result, classify=True, layout=_layout("base")
        )
        assert (out / "ev_composed.png").exists()

    def test_write_failure_propagates(self, tmp_path, monkeypatch):
        def boom(self, data):
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_bytes", boom)
        with pytest.raises(OSError, match="disk full"):
            _compose(tmp_path, _layout("base"))
