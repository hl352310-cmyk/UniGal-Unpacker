"""归档文件的只读访问入口。

为什么不用 ``Path.read_bytes()``
--------------------------------
视觉小说封包的体量很容易超过几 GB（例如 KrKrZ 的 ``data.xp3``），
一次性读进内存意味着：

- 解包 4 GB 的包需要 ≥4 GB 空闲内存，32 位 Python 直接失败，
  64 位也会把系统拖到换页；
- 读盘期间毫无进度、无法取消；
- 只解一两个文件时，为其余 99% 的数据白花了 IO 和内存。

改用 ``mmap`` 后，文件由操作系统按页缓存，进程只映射地址空间。
解包过程中每一次切片（``data[a:b]``）才真正触发读盘，
内存占用与「同时处理的文件大小」同阶，而不是归档总量。

用法
----
::

    with open_archive(path) as data:
        entries, _ = parse_ypf(data)      # data 支持切片、len、bytes 比较
        for e in entries:
            raw = data[e.offset:e.offset + e.comp_len]

注意
----
- ``data`` 是 ``mmap`` 对象（空文件时为 ``b""``），**不是** ``bytes``：
  切片仍返回 ``bytes``，所以下游解析代码不需要改动。
- 必须在 ``with`` 块内完成所有读取；退出后映射即失效。
  （Windows 上对已关闭的 mmap 做切片会抛 ``ValueError``。）
- 不要对切片结果长期持有并期待它共享内存——切片是拷贝。
"""

from __future__ import annotations

import mmap
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Union

__all__ = ["open_archive", "ArchiveData", "is_mapped"]

#: ``open_archive`` 产出的数据视图：真实文件为 mmap，空文件为 bytes
ArchiveData = Union[mmap.mmap, bytes]


@contextmanager
def open_archive(path: str | Path) -> Iterator[ArchiveData]:
    """以只读内存映射方式打开归档文件。

    参数
    ----
    path:
        归档文件路径。

    产出
    ----
    支持切片与 ``len()`` 的只读视图。空文件产出 ``b""``
    （``mmap`` 不接受零长度映射）。

    异常
    ----
    OSError:
        文件不存在或无权限。
    """
    path = Path(path)
    with open(path, "rb") as f:
        size = os.fstat(f.fileno()).st_size
        if size == 0:
            yield b""
            return

        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            yield mm
        finally:
            # 释放映射。切片结果都是独立 bytes，不会有 BufferError。
            mm.close()


def is_mapped(data: object) -> bool:
    """判断视图是否为真正的内存映射（测试与诊断用）。"""
    return isinstance(data, mmap.mmap)
