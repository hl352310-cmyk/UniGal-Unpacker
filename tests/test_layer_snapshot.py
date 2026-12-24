r"""真实 pimg 图层结构快照回放 + 异常结构防御测试。

快照由 ``tools/gen_layer_snapshot.py`` 生成，只含几何元数据与 SHA256，
不含任何图像像素（见 ``tests/data/layer_snapshot.json``）。

两层保障：

1. **快照回放**：50 个真实样本重新解析，图层表必须与生成时一致。
   任何人改了 ``_infer_roles`` / ``_find_layers`` / 分组规则，
   这里会立刻报出具体哪个文件的哪一层变了。
2. **异常结构防御**：构造字段错位/损坏的层对象，确认解析返回 None
   （退回"只输出散图"），而不是静默拼出一张错图。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from tests._samples import resolve_hint

from unigal.engines.kirikiri import pimg as pimg_mod
from unigal.engines.kirikiri import psb

SNAPSHOT = Path(__file__).parent / "data" / "layer_snapshot.json"
def _sample_dir() -> Path | None:
    """快照里的 source_hint 是环境变量占位符，解析后不存在则 None。"""
    if not SNAPSHOT.exists():
        return None
    hint = _load_snapshot().get("source_hint", "")
    if not hint:
        return None
    d = resolve_hint(hint)
    return d if d.exists() else None


def _load_snapshot() -> dict:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


@pytest.mark.skipif(not SNAPSHOT.exists(), reason="缺少图层快照")
@pytest.mark.skipif(_sample_dir() is None, reason="缺少真实 pimg 样本")
class TestLayerSnapshot:
    """回放 50 个真实样本的图层解析结果。"""

    def test_all_samples_match_snapshot(self):
        sample_dir = _sample_dir()
        assert sample_dir is not None
        snap = _load_snapshot()
        checked = 0
        mismatches: list[str] = []

        for entry in snap["entries"]:
            path = sample_dir / entry["name"]
            if not path.exists():
                mismatches.append(f"{entry['name']}: 样本文件缺失")
                continue

            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                mismatches.append(f"{entry['name']}: 样本内容变化（hash 不符）")
                continue

            layout = pimg_mod.probe_layers(data)
            actual = pimg_mod.describe_layers(layout) if layout else None
            if actual != entry["layers"]:
                mismatches.append(
                    f"{entry['name']}: 图层表变化 "
                    f"(期望 {len(entry['layers'] or [])} 层, 实际 {len(actual or [])} 层)"
                )
                continue

            actual_sets = {
                name: [L.chunk_name for L in items]
                for name, items in layout.sets().items()
            } if layout else {}
            if actual_sets != entry["sets"]:
                mismatches.append(f"{entry['name']}: 分组变化")

            checked += 1

        assert not mismatches, "快照回放失败:\n" + "\n".join(mismatches[:20])
        assert checked == snap["count"]

    def test_snapshot_has_expected_coverage(self):
        """快照本身要有足够的覆盖面，防止生成时意外筛掉大半样本。"""
        snap = _load_snapshot()
        assert snap["count"] >= 40
        with_layers = [e for e in snap["entries"] if e["layers"]]
        assert len(with_layers) >= 40
        # 至少要有一个多版本 CG（多组）和一个大层数样本（字段推断压力大）
        assert any(len(e["sets"]) >= 2 for e in with_layers)
        assert any(len(e["layers"]) >= 50 for e in with_layers)


class TestMalformedLayers:
    """异常结构必须退回 None，绝不能静默拼错。"""

    def test_fake_psb_without_tree_returns_none(self, tmp_path: Path):
        """没有值树的 PSB → probe_layers 返回 None。"""
        from tests.test_psb import build_psb  # 复用测试构造器

        data = build_psb([("chunk0", b"\x00" * 16)])
        assert pimg_mod.probe_layers(data) is None

    def test_corrupt_layer_offsets_return_none(self, monkeypatch):
        """层对象偏移表越界 → 不抛异常、返回 None。"""
        sample_dir = _sample_dir()
        if sample_dir is None:
            pytest.skip("缺少真实 pimg 样本")
        real = sample_dir / "ev113_mm.pimg"
        if not real.exists():
            pytest.skip("缺少真实样本")
        data = real.read_bytes()

        # 把值树里那段 bytes（层对象偏移表）篡改成超大偏移
        tree = psb.parse_tree(data)
        blob_key = next((k for k, v in tree.items() if isinstance(v, bytes)), None)
        assert blob_key is not None

        # 破坏层对象偏移表，让所有层偏移指向文件外
        from unigal.engines.kirikiri.psb import read_header

        header = read_header(data)
        payload = bytearray(data)
        spans = psb.parse_tree(data, with_spans=True)[1]
        base = header.field("entries_table")
        start = base + spans[blob_key][0]
        # 偏移表的每个 stride 字节全部置 0xFF（指向远超文件尾）
        for i in range(len(tree[blob_key])):
            payload[start + i] = 0xFF

        # 对外入口必须吞掉损坏并返回 None（退化成只输出散图）
        layout = pimg_mod.probe_layers(bytes(payload))
        assert layout is None, "损坏的层偏移必须退回 None，不能静默拼图"

    def test_layer_count_too_small_returns_none(self):
        """_infer_roles 对少于 2 层的输入必须拒绝。"""
        assert pimg_mod._infer_roles(
            [(1, 2, 3, 4, 5, 6, 7, 8, 9, 10)],
            {(100, 100)},
            (100, 100),
        ) is None

    def test_inconsistent_field_width_returns_none(self):
        """各层字段数不一致 → 推断失败，退回固定布局/散图。"""
        assert pimg_mod._infer_roles(
            [
                (1, 2, 3, 4, 5, 6, 7, 8, 9, 100),
                (1, 2, 3, 4, 5, 6, 7, 8, 9),
            ],
            {(100, 100)},
            (100, 100),
        ) is None
