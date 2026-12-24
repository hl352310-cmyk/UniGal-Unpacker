r"""新格式（KIF/OVK/OWP/LAC0/G00）真实样本回归回放。

清单由 ``tools/gen_new_format_manifest.py`` 生成，只含 SHA256 与索引元数据，
不含任何游戏素材。样本不在本机时自动 skip——CI 不依赖游戏文件。

回放内容：
1. 源文件大小 + SHA256（确认同一批文件）
2. 解析结果（条目数 / 前 8 条元数据）与清单一致
3. 解码后载荷的抽样 SHA256 一致（内容层回归）
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from tests._samples import resolve_hint

from unigal.engines.g00 import g00
from unigal.engines.kif import kif
from unigal.engines.lac import lac
from unigal.engines.ovk import ovk
from unigal.engines.owp import owp

MANIFEST = Path(__file__).parent / "data" / "new_format_manifest.json"
CHUNK = 1024 * 1024


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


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


@pytest.mark.skipif(not MANIFEST.exists(), reason="缺少新格式回归清单")
@pytest.mark.skipif(_root() is None, reason="本机缺少新格式真实样本")
class TestNewFormatManifest:
    def test_identity_and_parsing(self):
        root = _root()
        assert root is not None
        manifest = _load()
        problems: list[str] = []

        for rec in manifest["records"]:
            path = root / rec["path"]
            if not path.exists():
                problems.append(f"{rec['path']}: 文件缺失")
                continue

            # 大文件只记大小，不读全文件
            if rec.get("skipped_large"):
                if path.stat().st_size != rec["size"]:
                    problems.append(f"{rec['path']}: 大文件大小变化")
                continue

            if path.stat().st_size != rec["size"]:
                problems.append(f"{rec['path']}: 大小变化")
                continue
            if _file_sha256(path) != rec["sha256"]:
                problems.append(f"{rec['path']}: SHA256 变化")
                continue

            # 负例（正确拒绝的非目标格式）：只校验身份
            if "error" in rec:
                continue

            try:
                raw = path.read_bytes()
                fmt = rec["format"]
                if fmt == "int":
                    arc = kif.parse_kif(raw, verify=False)
                    entries = [[e.name, e.size] for e in arc.entries[:8]]
                    actual_hash = [
                        _sha256(kif.extract(raw, e, arc)) for e in arc.entries[:3]
                    ]
                elif fmt == "ovk":
                    arc = ovk.parse_ovk(raw, path.stem)
                    entries = [[e.name, e.size] for e in arc.entries[:8]]
                    actual_hash = [_sha256(ovk.extract(raw, e)) for e in arc.entries[:3]]
                elif fmt == "owp":
                    dec = owp.decode(raw)
                    if len(dec) != rec["decoded_size"] or _sha256(dec) != rec["decoded_sha256"]:
                        problems.append(f"{rec['path']}: OWP 解码结果变化")
                    continue
                elif fmt == "g00" or fmt == "g01":
                    dec = g00.decode_g00(raw)
                    if len(dec) != rec["decoded_size"] or _sha256(dec) != rec["decoded_sha256"]:
                        problems.append(f"{rec['path']}: G00 解码结果变化")
                    continue
                elif fmt == "pak":
                    arc = lac.parse_lac(raw)
                    entries = [[e.name, e.size] for e in arc.entries[:8]]
                    actual_hash = None
                else:
                    continue
            except Exception as e:
                problems.append(f"{rec['path']}: 解析失败 {type(e).__name__}: {e}")
                continue

            if len(entries) != len(rec.get("sample_entries", [])):
                problems.append(f"{rec['path']}: 条目元数据数量变化")
            elif entries != rec["sample_entries"]:
                problems.append(f"{rec['path']}: 条目元数据变化")
            if actual_hash is not None and actual_hash != rec.get("payload_sha256"):
                problems.append(f"{rec['path']}: 载荷内容变化")

        assert not problems, "新格式回归失败:\n" + "\n".join(problems[:20])
        assert len(manifest["records"]) >= 100

    def test_manifest_covers_all_new_formats(self):
        manifest = _load()
        formats = {r.get("format") for r in manifest["records"]}
        assert {"int", "ovk", "owp", "g00", "g01", "pak"} <= formats
