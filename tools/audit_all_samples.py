r"""扫描用户提供的所有游戏样本，生成引擎/加密覆盖表。

只读取索引（list_entries），不解包内容——目的是快速确认：
- 每个封包能被哪个引擎识别
- 条目数是否正常（0 条 = 索引解析失败）
- 是否有 hash 名条目（加密特征）

用法::

    python tools/audit_all_samples.py [输出 JSON 路径]
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unigal import default_registry  # noqa: E402

#: 样本根可用环境变量覆盖（未设时回退作者本机默认布局）
ROOTS = [
    Path(os.environ.get("UNIGAL_SAMPLE_ROOT") or "D:/GAL"),
    Path(os.environ.get("UNIGAL_SAMPLE_ROOT_2") or "D:/GAL_2"),
]
ARCHIVE_EXTS = {
    ".xp3", ".pak", ".arc", ".nsa", ".ypf", ".int", ".dat",
    ".ovk", ".owp", ".g00", ".kif",
}
HASH_RE = re.compile(r"^[0-9a-f]{32}$")


def main() -> int:
    registry = default_registry()
    out: list[dict] = []
    archives: list[Path] = []

    for root in ROOTS:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in ARCHIVE_EXTS:
                continue
            if "_unpacked" in str(p):
                continue
            archives.append(p)

    print(f"发现 {len(archives)} 个候选封包", file=sys.stderr)

    for p in sorted(archives):
        rec: dict = {
            "path": str(p),
            "game": p.relative_to(p.parents[1]).parts[0] if len(p.parents) > 1 else "?",
            "name": p.name,
            "size_mb": round(p.stat().st_size / 1024 / 1024, 1),
            "ext": p.suffix.lower(),
        }
        try:
            adapter = None
            for a in registry.all():
                try:
                    if a.can_handle(p):
                        adapter = a
                        break
                except Exception:
                    continue
            if adapter is None:
                rec["status"] = "unrecognized"
                out.append(rec)
                continue
            rec["engine"] = adapter.engine_id
            entries = adapter.list_entries(p)
            rec["entries"] = len(entries)
            hash_names = sum(1 for e in entries if HASH_RE.fullmatch(e.name))
            rec["hash_named"] = hash_names
            rec["encrypted"] = hash_names > max(1, len(entries) * 0.5)
            rec["status"] = "ok" if entries else "empty"
        except Exception as e:
            rec["status"] = "error"
            rec["error"] = f"{type(e).__name__}: {str(e)[:100]}"
        out.append(rec)
        print(f"  {rec.get('status'):12s} {rec['name'][:40]:40s} "
              f"{rec.get('engine', '-'):12s} {rec.get('entries', '-')}", file=sys.stderr)

    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("sample_audit.json")
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    # 汇总
    print("\n=== 汇总 ===", file=sys.stderr)
    print("按状态:", dict(Counter(r["status"] for r in out)), file=sys.stderr)
    print("按引擎:", dict(Counter(r.get("engine", "-") for r in out)), file=sys.stderr)
    enc = [r for r in out if r.get("encrypted")]
    print(f"加密包: {len(enc)} 个", file=sys.stderr)
    games = {r["game"] for r in enc}
    print("涉及游戏:", sorted(games), file=sys.stderr)
    print(f"\n结果写入: {dest}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
