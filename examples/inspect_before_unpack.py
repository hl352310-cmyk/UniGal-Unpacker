r"""先预览再解包：用 list_entries() 摸清封包结构，选择性解包。

用法::

    python examples/inspect_before_unpack.py game/data.xp3 ./out

演示的 API：

* ``Orchestrator.list_entries()`` 不解包就列出内容
* ``ArchiveEntry`` 的 name / size / compressed / extension
* 直接调 ``EngineAdapter.unpack(filters=...)`` 做选择性提取
* ``FilterSpec`` 的通配符匹配
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from unigal import Orchestrator, default_registry
from unigal.core.filters import FilterSpec


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(f"用法: {argv[0]} <封包路径> <输出目录>")
        return 2

    archive = Path(argv[1])
    out = Path(argv[2])

    registry = default_registry()
    orch = Orchestrator(registry)

    # 1) 只解析索引，不落盘
    try:
        entries = orch.list_entries(archive)
    except Exception as e:
        print(f"无法列出索引（加密包需 --key-file 或 key 参数）: {e}")
        return 1
    print(f"封包里有 {len(entries)} 个文件")
    ext_count = Counter(e.extension for e in entries)
    for ext, n in ext_count.most_common(10):
        print(f"  .{ext or '(无)':10} {n}")

    # 2) 只看图片，挑前 10 个打印
    images = [e for e in entries if e.extension in ("png", "tlg", "pimg", "jpg")]
    print(f"\n图片 {len(images)} 个，前 10 个:")
    for e in images[:10]:
        print(f"  {e.name}  {e.size:,} B  compressed={e.compressed}")

    # 3) 只解图片（其他文件跳过）
    adapter = orch.resolve_adapter(archive)
    filters = FilterSpec(include=["*.png", "*.tlg", "*.pimg", "*.jpg"])
    out.mkdir(parents=True, exist_ok=True)
    result = adapter.unpack(archive, out, filters=filters)
    print(f"\n实际解出 {result.total} 个文件，跳过 {result.skipped} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
