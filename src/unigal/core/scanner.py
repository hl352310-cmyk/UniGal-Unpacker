"""递归扫描目录，发现可解包的封包文件。

设计要点：
* 按注册引擎的扩展名快速筛选，避免对大量无关文件做 magic 探测
* 筛出的候选再用 registry.detect() 验证 magic（扩展名会骗人，magic 不会）
* 跳过输出目录与临时目录，避免解包产物被当成输入重复扫描
* 结果按路径排序，保证可复现

用法::

    from unigal.core.scanner import scan_archives
    archives = scan_archives(Path("D:/GAL/SomeGame"), registry)
"""

from __future__ import annotations

import os
from pathlib import Path

from .registry import EngineRegistry

#: 默认跳过的目录名（大小写不敏感）——解包产物与临时目录
DEFAULT_SKIP_DIRS = frozenset({
    "_unpacked", "unpack_output", "unpacked", "output", "out",
    "__macosx", "$recycle.bin", "system volume information",
    "_internal",  # PyInstaller 桌面版自带目录
})


def supported_extensions(registry: EngineRegistry) -> set[str]:
    """收集注册表里所有引擎声明的扩展名（小写）。"""
    return {
        ext.lower()
        for adapter in registry.all()
        for ext in adapter.extensions
    }


def should_skip_dir(name: str, extra: set[str] | None = None) -> bool:
    low = name.lower()
    if low in DEFAULT_SKIP_DIRS:
        return True
    if low.startswith("."):
        return True
    if extra and low in extra:
        return True
    return False


def scan_archives(
    root: str | Path,
    registry: EngineRegistry,
    *,
    recursive: bool = True,
    verify_magic: bool = True,
    skip_dirs: set[str] | None = None,
    exclude: set[Path] | None = None,
) -> list[Path]:
    """扫描 ``root`` 下可解包的封包。

    Parameters
    ----------
    root:
        目录路径。文件会被当作单元素列表处理。
    registry:
        引擎注册中心，用于取扩展名与验证 magic。
    recursive:
        False 时只扫描顶层。
    verify_magic:
        True 时对候选调用 ``registry.detect()`` 二次确认，
        过滤掉扩展名相同但 magic 不符的文件。
    skip_dirs:
        额外要跳过的目录名（小写）。
    exclude:
        要排除的具体路径集合（如临时解压目录）。
    """
    root = Path(root)
    if root.is_file():
        return [root] if _candidate(root, registry, verify_magic) else []

    exts = supported_extensions(registry)
    found: list[Path] = []

    walker = os.walk(root) if recursive else os.walk(root, topdown=True)
    for dirpath, dirnames, filenames in walker:
        if not recursive:
            dirnames[:] = []
        else:
            dirnames[:] = [
                d for d in dirnames if not should_skip_dir(d, skip_dirs)
            ]

        for name in filenames:
            p = Path(dirpath) / name
            if exclude and any(p == e or e in p.parents for e in exclude):
                continue
            if p.suffix.lower() not in exts:
                continue
            if _candidate(p, registry, verify_magic):
                found.append(p)

    return sorted(found)


def _candidate(path: Path, registry: EngineRegistry, verify_magic: bool) -> bool:
    if not path.is_file():
        return False
    if not verify_magic:
        return True
    try:
        return registry.detect(path) is not None
    except (OSError, ValueError):
        return False
