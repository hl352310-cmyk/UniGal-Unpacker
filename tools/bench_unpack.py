"""解包性能基准：对每个引擎测真实封包的索引解析与解包速率。

输出到 D:/perf_test，测完需手动清理（本环境删除会进回收站）。
用法: python tools/bench_unpack.py [--max-mb 400]
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unigal import default_registry  # noqa: E402

#: 样本根可用环境变量覆盖（未设时回退作者本机默认布局）
ROOTS = [
    Path(os.environ.get("UNIGAL_SAMPLE_ROOT") or "D:/GAL"),
    Path(os.environ.get("UNIGAL_SAMPLE_ROOT_2") or "D:/GAL_2"),
]
EXTS = {".xp3", ".pak", ".arc", ".nsa", ".ypf", ".int", ".ovk", ".owp", ".g00", ".kif"}


def pick_samples(max_mb: int) -> dict[str, list[Path]]:
    reg = default_registry()
    by_engine: dict[str, list[Path]] = {}
    for root in ROOTS:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in EXTS:
                continue
            if "_unpacked" in str(p):
                continue
            try:
                a = next((x for x in reg.all() if x.can_handle(p)), None)
            except Exception:
                continue
            if a:
                by_engine.setdefault(a.engine_id, []).append(p)
    # 每个引擎选 <max_mb 的最大包；若没有则取最小的
    for eng, files in by_engine.items():
        files.sort(key=lambda x: -x.stat().st_size)
        fit = [f for f in files if f.stat().st_size <= max_mb * 1024 * 1024]
        by_engine[eng] = [fit[0] if fit else files[-1]]
    return by_engine


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-mb", type=int, default=400)
    ap.add_argument("--out", default="D:/perf_test")
    args = ap.parse_args()

    reg = default_registry()
    out_root = Path(args.out)
    samples = pick_samples(args.max_mb)

    print(f"{'引擎':<12}{'包':<26}{'条目':>7}{'MB':>8}{'索引ms':>9}{'解包s':>9}{'文件/秒':>9}{'MB/秒':>8}")
    print("-" * 96)
    rows = []
    for eng, files in sorted(samples.items()):
        p = files[0]
        adapter = next(x for x in reg.all() if x.can_handle(p))
        size_mb = p.stat().st_size / 1024 / 1024

        t0 = time.perf_counter()
        entries = adapter.list_entries(p)
        t_index = (time.perf_counter() - t0) * 1000

        dest = out_root / eng
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)

        t0 = time.perf_counter()
        result = adapter.unpack(p, dest)
        t_unpack = time.perf_counter() - t0

        n = len(result.items)
        fps = n / t_unpack if t_unpack > 0 else 0
        mps = size_mb / t_unpack if t_unpack > 0 else 0
        rows.append((eng, n, t_unpack, fps))
        print(f"{eng:<12}{p.name[:24]:<26}{len(entries):>7}{size_mb:>8.0f}"
              f"{t_index:>9.0f}{t_unpack:>9.2f}{fps:>9.0f}{mps:>8.1f}")

    print("\n按「每文件耗时」排序（慢 -> 快）:")
    for eng, n, t, fps in sorted(rows, key=lambda r: (r[2] / r[1] if r[1] else 0), reverse=True):
        per = (t / n * 1000) if n else 0
        print(f"  {eng:<12} {per:8.2f} ms/文件  ({n} 文件, {t:.2f}s)")

    print(f"\n输出目录: {out_root}（测完请删除并清空回收站）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
