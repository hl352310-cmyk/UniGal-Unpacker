r"""从真实游戏封包生成回归清单（只含校验值，不含版权素材）。

对每个封包记录：

* 路径、大小、SHA256（身份标识）
* 解析出的条目数、分类统计
* 每个条目的 名字 + 大小 + SHA256（内容校验，但不保存内容本身）

输出 JSON 可在 CI 里回放：重新解析同一批封包，逐项比对。
只要解析行为（索引、偏移、解包内容）有任何变化，校验值就会不符。

语义说明：``output_hashes`` 记录的是**生成清单那一刻磁盘上的产物**，
不是"当前代码应当输出的预期值"。改动解码器后应重新解包并重生成清单；
生成器只存 hash，不复制任何游戏素材。

用法::

    python tools/gen_sample_manifest.py "$UNIGAL_SAMPLE_ROOT_1" \
        tests/data/sample_manifest.json

注意：源封包必须有同名解包产物在 ``<root>/Unpack_Output`` 下，
脚本才能算条目的内容 hash。没有产物时只记录索引信息。

脱敏：默认把 ``root_hint`` 写成传入的绝对路径；设环境变量
``UNIGAL_MANIFEST_ROOT_HINT='$UNIGAL_SAMPLE_ROOT_1'`` 可只写环境变量
占位符（测试端由 ``tests/_samples.py`` 解析）。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unigal import default_registry  # noqa: E402
from unigal.core.orchestrator import Orchestrator  # noqa: E402

CHUNK = 1024 * 1024


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def entry_hashes(root: Path, output_root: Path, archive: Path) -> dict[str, tuple[int, str]]:
    """收集某个封包的解包产物：相对路径 -> (大小, SHA256)。"""
    # 输出目录约定：Unpack_Output/<顶层游戏名>/<archive_stem>/
    # 注意源封包常在更深的子目录（如 as9ninekrkr/as9nine krkr/），
    # 但输出用的是相对 root 的第一段作为游戏名。
    rel = archive.relative_to(root).parts[0]
    out_dir = output_root / rel / archive.stem
    if not out_dir.exists():
        return {}

    result: dict[str, tuple[int, str]] = {}
    for f in sorted(out_dir.rglob("*")):
        if not f.is_file() or f.suffix.lower() == ".json":
            continue
        key = f.relative_to(out_dir).as_posix()
        result[key] = (f.stat().st_size, file_sha256(f))
    return result


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    root = Path(argv[1])
    output = Path(argv[2])
    output_root = root / "Unpack_Output"

    registry = default_registry()
    orch = Orchestrator(registry)

    # 纳入所有已支持引擎的封包扩展名；can_handle 会进一步按 magic 过滤
    archive_exts = (".xp3", ".nsa", ".ypf", ".pak", ".arc")
    archives = sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in archive_exts
        and "Unpack_Output" not in p.parts
    )

    records = []
    for arc in archives:
        print(f"处理 {arc.relative_to(root)} ...", flush=True)
        rec: dict = {
            "path": arc.relative_to(root).as_posix(),
            "size": arc.stat().st_size,
            "sha256": file_sha256(arc),
        }

        # 只解析索引，不解包（list_entries 对各引擎都很快）
        try:
            adapter = next(a for a in registry.all() if a.can_handle(arc))
        except StopIteration:
            # 扩展名对但 magic 不匹配的（如伪装成 .ypf 的 MPEG-PS）跳过
            continue
        try:
            entries = adapter.list_entries(arc)
            rec["entry_count"] = len(entries)
            # 索引层校验：前 20 个条目名字+大小（避免清单过大）
            rec["sample_entries"] = [
                [e.name, e.size, e.uncompressed_size]
                for e in entries[:20]
            ]
        except Exception as e:
            rec["index_error"] = f"{type(e).__name__}: {e}"
            records.append(rec)
            continue

        # 产物内容校验（只存 hash）
        hashes = entry_hashes(root, output_root, arc)
        rec["output_count"] = len(hashes)
        # 对大包抽样：按名字排序取固定位置，避免清单爆炸
        items = sorted(hashes.items())
        step = max(1, len(items) // 40)
        rec["output_hashes"] = [
            [name, size, digest]
            for name, (size, digest) in items[::step][:40]
        ]
        records.append(rec)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "description": "real-game archive manifest (hashes only, no copyrighted data)",
                "root_hint": os.environ.get("UNIGAL_MANIFEST_ROOT_HINT") or str(root),
                "count": len(records),
                "archives": records,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"已写入 {output}: {len(records)} 个封包")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
