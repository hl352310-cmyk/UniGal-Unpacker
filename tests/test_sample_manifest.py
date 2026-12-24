r"""真实游戏封包回归清单回放（只校验，不复制素材）。

清单由 ``tools/gen_sample_manifest.py`` 生成（``root_hint`` 只写环境变量
占位符，本机路径由 ``tests/_samples.py`` 解析），位于
``tests/data/sample_manifest.json``，只含 SHA256 与索引元数据。

回放内容：

1. 源封包大小 + SHA256（确认是同一批文件）
2. ``list_entries()`` 重新解析，条目数与前 20 条元数据必须一致
3. 已解包产物的抽样内容 hash 必须一致

样本不在本机时自动 skip——CI 上不依赖 7.5 GB 的游戏文件，
这个测试是给本地开发者跑的回归保护。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from tests._samples import resolve_hint

from unigal import default_registry

MANIFEST = Path(__file__).parent / "data" / "sample_manifest.json"
CHUNK = 1024 * 1024


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def _load() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _root() -> Path | None:
    """从清单里的 root_hint 找样本根目录；不存在则返回 None。

    root_hint 是 ``$UNIGAL_SAMPLE_ROOT_1`` 这类环境变量占位符，
    由 ``tests/_samples.py`` 解析（未设环境变量时回退作者本机默认路径）。
    """
    if not MANIFEST.exists():
        return None
    hint = _load().get("root_hint", "")
    if not hint:
        return None
    root = resolve_hint(hint)
    return root if root.exists() else None


@pytest.mark.skipif(not MANIFEST.exists(), reason="缺少样本清单")
@pytest.mark.skipif(_root() is None, reason="本机缺少真实游戏样本")
class TestSampleManifest:
    def test_archive_hashes_match(self):
        root = _root()
        assert root is not None
        manifest = _load()
        problems: list[str] = []

        for rec in manifest["archives"]:
            path = root / rec["path"]
            if not path.exists():
                problems.append(f"{rec['path']}: 文件缺失")
                continue
            if path.stat().st_size != rec["size"]:
                problems.append(f"{rec['path']}: 大小变化")
                continue
            if _sha256(path) != rec["sha256"]:
                problems.append(f"{rec['path']}: SHA256 变化")

        assert not problems, "源封包校验失败:\n" + "\n".join(problems)
        assert len(manifest["archives"]) == manifest["count"]

    def test_index_reparses_identically(self):
        root = _root()
        assert root is not None
        manifest = _load()
        registry = default_registry()
        problems: list[str] = []

        for rec in manifest["archives"]:
            if "index_error" in rec:
                continue
            path = root / rec["path"]
            try:
                adapter = next(a for a in registry.all() if a.can_handle(path))
                entries = adapter.list_entries(path)
            except Exception as e:
                problems.append(f"{rec['path']}: 重新解析失败 {type(e).__name__}: {e}")
                continue

            if len(entries) != rec["entry_count"]:
                problems.append(
                    f"{rec['path']}: 条目数 {rec['entry_count']} -> {len(entries)}"
                )
                continue

            actual = [[e.name, e.size, e.uncompressed_size] for e in entries[:20]]
            if actual != rec["sample_entries"]:
                problems.append(f"{rec['path']}: 前 20 条索引元数据变化")

        assert not problems, "索引回放失败:\n" + "\n".join(problems[:20])

    def test_output_hashes_match(self):
        root = _root()
        assert root is not None
        manifest = _load()
        problems: list[str] = []

        for rec in manifest["archives"]:
            hashes = rec.get("output_hashes", [])
            if not hashes:
                continue
            arc = root / rec["path"]
            game = arc.relative_to(root).parts[0]
            out_dir = root / "Unpack_Output" / game / arc.stem
            for name, size, digest in hashes:
                p = out_dir / name
                if not p.exists():
                    problems.append(f"{rec['path']} / {name}: 产物缺失")
                elif p.stat().st_size != size:
                    problems.append(f"{rec['path']} / {name}: 大小变化")
                elif _sha256(p) != digest:
                    problems.append(f"{rec['path']} / {name}: 内容变化")

        assert not problems, "产物校验失败:\n" + "\n".join(problems[:20])

    def test_manifest_covers_all_four_games(self):
        manifest = _load()
        paths = " ".join(r["path"] for r in manifest["archives"])
        for game in ("ATRI", "as9ninekrkr", "clannad", "缘之空"):
            assert game in paths, f"清单缺少 {game} 的封包"
