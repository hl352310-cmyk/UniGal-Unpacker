r"""真实游戏样本的内容级回归测试。

与 ``test_sample_manifest.py`` 的区别：那个只校验源文件 hash 和索引元数据，
**不解包、不检查解码内容对错**——CZ4 红蓝反了、pimg 没删、进度不刷新
这类 bug 它一个都抓不到。这里直接对真实封包解包，检查内容不变量。

样本来自用户实际解包过的游戏；本机不存在时自动 skip（CI 友好）。
每个用例都对应一个真实修过的 bug，防止回归。
"""

from __future__ import annotations

import os
import statistics
import struct
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from unigal import default_registry  # noqa: E402
from unigal.core.batch import scan_unpack  # noqa: E402
from unigal.core.orchestrator import Orchestrator  # noqa: E402
from unigal.engines.keypak import cz4, keypak  # noqa: E402
from unigal.core.reader import open_archive  # noqa: E402

from tests._samples import sample_root  # noqa: E402

HARMONIA = sample_root("") / "【PC】Harmonia Full HD Edition/files/image/EVENTCG.PAK"
KANON = sample_root("") / "Kanon Full HD Edition/files/image/EVENTCG.PAK"
GRAY_PHANTOM = sample_root("_2") / "【KRKR】灰色幻影扳机vol.1"
MELTING_WIND = sample_root("_2") / "【kr】融化的风花与白兔"


def _unpack(archive: Path, out: Path) -> object:
    return Orchestrator(default_registry()).unpack(
        archive, out, classify=False
    )


class TestCz4ColorFidelity:
    """CZ4 解码必须保持正确的 RGB 通道顺序（bug: 红蓝反了，肤色变蓝）。"""

    @pytest.mark.skipif(not HARMONIA.exists(), reason="本机无 Harmonia 样本")
    def test_harmonia_colors_are_not_blue_dominant(self, tmp_path):
        with open_archive(HARMONIA) as data:
            arc = keypak.parse_keypak(data)
            # 取前 20 张，避免测试太慢
            ratios = []
            for entry in arc.entries[:20]:
                raw = keypak.extract(data, entry)
                if not cz4.is_cz(raw):
                    continue
                img = cz4.decode_cz(raw)
                # 只统计不透明像素：CZ4 有约一半 alpha=0 的透明区域，
                # 那些像素的 RGB 无意义，混进来会淹没真实颜色分布。
                rgba = img.rgba
                pairs = [
                    (rgba[i], rgba[i + 2])
                    for i in range(0, len(rgba), 4 * 13)
                    if rgba[i + 3] == 255
                    and not (rgba[i] > 235 and rgba[i + 2] > 235)
                ]
                if pairs:
                    ratios.append(statistics.mean(r for r, _ in pairs) -
                                  statistics.mean(b for _, b in pairs))
        assert ratios, "没有解出任何 CZ4 图片"
        # 修复前：40 张里 34 张 B>R，平均 R-B = -15
        # 修复后：应多数 R>B
        assert sum(1 for d in ratios if d > 0) > len(ratios) * 0.6, (
            f"红蓝通道可能反转：{sum(1 for d in ratios if d > 0)}/{len(ratios)} 张红>蓝"
        )

    @pytest.mark.skipif(not KANON.exists(), reason="本机无 Kanon 样本")
    def test_kanon_cz4_decodes(self, tmp_path):
        """Kanon 也用 CZ 系列——至少确认能解码出有效图片。"""
        with open_archive(KANON) as data:
            arc = keypak.parse_keypak(data)
            count = 0
            for entry in arc.entries[:5]:
                raw = keypak.extract(data, entry)
                if cz4.is_cz(raw):
                    img = cz4.decode_cz(raw)
                    assert img.width > 0 and img.height > 0
                    png = cz4.to_png(img)
                    assert png[:8] == b"\x89PNG\r\n\x1a\n"
                    count += 1
            assert count > 0


class TestPimgCleanup:
    """XP3 内 pimg 解码后不能残留原始文件（bug: 解码后没删，用户打不开）。"""

    @pytest.mark.skipif(not GRAY_PHANTOM.exists(), reason="本机无灰色幻影扳机样本")
    def test_no_pimg_left_after_scan(self, tmp_path):
        scan_unpack(
            GRAY_PHANTOM, tmp_path / "out", default_registry(),
            organize_by_kind=True,
        )
        leftovers = list((tmp_path / "out").rglob("*.pimg"))
        assert not leftovers, f"解包后仍有 {len(leftovers)} 个 pimg 残留"

    @pytest.mark.skipif(not GRAY_PHANTOM.exists(), reason="本机无灰色幻影扳机样本")
    def test_pimg_produces_pngs(self, tmp_path):
        out = tmp_path / "out"
        scan_unpack(GRAY_PHANTOM, out, default_registry(), organize_by_kind=True)
        pngs = list(out.rglob("*.png"))
        assert len(pngs) > 100, f"pimg 应解码出大量 PNG，实得 {len(pngs)}"


class TestBatchProgressGranularity:
    """批量解包进度必须细分到条目级（bug: 每包才更新一次，看起来卡死）。"""

    @pytest.mark.skipif(not MELTING_WIND.exists(), reason="本机无融化的风花与白兔样本")
    def test_progress_updates_frequently(self, tmp_path):
        seen: list[tuple[int, int]] = []
        scan_unpack(
            MELTING_WIND, tmp_path / "out", default_registry(),
            progress=lambda done, total, _name: seen.append((done, total)),
            organize_by_kind=False,
        )
        archives = len(list(MELTING_WIND.rglob("*.xp3")))
        # 修复前：每个封包 1 次回调（6 次）；修复后：数千次
        assert len(seen) > archives * 10, (
            f"进度回调太少：{len(seen)} 次，{archives} 个封包"
        )
        # 进度必须单调递增且归一化到 [0, 1]
        fracs = [d / t for d, t in seen if t > 0]
        assert all(0 <= f <= 1 for f in fracs)
        assert fracs == sorted(fracs), "进度出现回退"
