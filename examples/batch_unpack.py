r"""批量解包示例：遍历目录，逐封包解包并汇总。

用法::

    python examples/batch_unpack.py "$UNIGAL_SAMPLE_ROOT_1" ./out

演示的 API：

* ``default_registry()`` / ``Orchestrator``
* ``unpack_many()`` 批量解包（单封包失败不中断）
* ``UnpackResult.count_by_kind()`` / ``warnings`` / ``failed``
* ``report=True`` 写 JSON 报告
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from unigal import Orchestrator, default_registry

# 直接从 registry 取所有已注册引擎的扩展名，新增引擎时无需改这里
SUPPORTED = tuple({
    ext.lower()
    for adapter in default_registry().all()
    for ext in adapter.extensions
})


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(f"用法: {argv[0]} <归档目录> <输出目录>")
        return 2

    root = Path(argv[1])
    out = Path(argv[2])
    archives = sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in SUPPORTED
        and "out" not in p.parts  # 避免把输出目录里的文件再解一遍
    )
    print(f"找到 {len(archives)} 个封包")

    orch = Orchestrator(default_registry())
    results = orch.unpack_many(archives, out, report=True)

    kinds: Counter = Counter()
    total_files = 0
    total_failed = 0
    for result in results:
        total_files += result.total
        total_failed += result.failed
        kinds.update(result.count_by_kind())
        if result.warnings:
            print(f"  {result.archive_path.name}: {len(result.warnings)} 条警告")

    print(f"\n解出 {total_files} 个文件，单条目失败 {total_failed}")
    print("分类统计:")
    for kind, count in sorted(kinds.items(), key=lambda kv: -kv[1]):
        print(f"  {kind.value:14} {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
