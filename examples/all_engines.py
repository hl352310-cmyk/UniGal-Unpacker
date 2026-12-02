r"""12 引擎一览：列出所有注册引擎、能力与目标扩展名，并做引擎探测演示。

用法::

    python examples/all_engines.py                 # 列出引擎
    python examples/all_engines.py path/to/file    # 探测单个文件

演示的 API：

* ``default_registry().all()`` 遍历所有适配器
* ``EngineAdapter.engine_id`` / ``display_name`` / ``extensions`` / ``capabilities``
* ``supports()`` 查询能力
* ``EngineRegistry.detect()`` 只识别不解包
"""

from __future__ import annotations

import sys
from pathlib import Path

from unigal import default_registry
from unigal.core.models import Capability


def list_engines() -> None:
    registry = default_registry()
    print(f"已注册 {len(registry)} 个引擎：\n")
    print(f"{'ID':<12} {'名称':<20} {'扩展名':<28} 能力")
    print("-" * 80)
    for adapter in registry.all():
        exts = ", ".join(adapter.extensions)
        caps = []
        if adapter.supports(Capability.ENCRYPTION):
            caps.append("加密")
        if adapter.supports(Capability.SELECTIVE_EXTRACTION):
            caps.append("可选提取")
        if adapter.supports(Capability.LAYER_COMPOSITING):
            caps.append("图层合成")
        print(f"{adapter.engine_id:<12} {adapter.display_name:<20} {exts:<28} {'/'.join(caps) or '-'}")


def detect(path: Path) -> None:
    registry = default_registry()
    adapter = registry.detect(path)
    print(f"文件: {path}")
    print(f"引擎: {adapter.engine_id if adapter else '未识别'}")
    if adapter is not None:
        print(f"名称: {adapter.display_name}")
        print(f"扩展名: {', '.join(adapter.extensions)}")
        try:
            entries = adapter.list_entries(path)
            print(f"条目数: {len(entries)}")
            for entry in entries[:5]:
                print(f"  {entry.name}  ({entry.size} bytes)")
        except Exception as e:
            print(f"索引解析失败: {type(e).__name__}: {e}")


def main(argv: list[str]) -> int:
    if len(argv) == 1:
        list_engines()
        return 0
    if len(argv) == 2:
        detect(Path(argv[1]))
        return 0
    print(f"用法: {argv[0]} [文件路径]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
