r"""KCAP PAK 真实样本回归清单回放（只校验，不复制素材）。

清单由 ``tools/gen_sample_manifest.py`` 生成（``root_hint`` 为环境变量
``$UNIGAL_SAMPLE_ROOT_PAK`` 占位符），记录 23 个 PAK 的 SHA256 + 索引元数据。
本机无样本时自动 skip：把 ``UNIGAL_SAMPLE_ROOT_PAK`` 指向样本目录即可回放。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests._samples import resolve_hint

from unigal import default_registry

MANIFEST = Path(__file__).parent / "data" / "pak_manifest.json"


def _load() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _root() -> Path | None:
    if not MANIFEST.exists():
        return None
    hint = _load().get("root_hint", "")
    if not hint:
        return None
    root = resolve_hint(hint)
    return root if root.exists() else None


@pytest.mark.skipif(not MANIFEST.exists(), reason="缺少 PAK 样本清单")
@pytest.mark.skipif(_root() is None, reason="本机缺少 PAK 样本")
class TestPakManifest:
    def test_all_paks_parse(self):
        root = _root()
        assert root is not None
        manifest = _load()
        registry = default_registry()
        problems: list[str] = []

        assert manifest["count"] == len(manifest["archives"])
        assert sum("index_error" in a for a in manifest["archives"]) == 0

        for rec in manifest["archives"]:
            if "index_error" in rec:
                continue
            path = root / rec["path"]
            try:
                adapter = next(a for a in registry.all() if a.can_handle(path))
                entries = adapter.list_entries(path)
            except Exception as e:
                problems.append(f"{rec['path']}: 解析失败 {type(e).__name__}: {e}")
                continue
            if len(entries) != rec["entry_count"]:
                problems.append(
                    f"{rec['path']}: 条目数 {rec['entry_count']} -> {len(entries)}"
                )
                continue
            actual = [[e.name, e.size, e.uncompressed_size] for e in entries[:20]]
            if actual != rec["sample_entries"]:
                problems.append(f"{rec['path']}: 前 20 条索引元数据变化")

        assert not problems, "PAK 索引回放失败:\n" + "\n".join(problems[:20])
