"""密钥 / 解密材料的加载工具。

目前唯一的密钥形态是 Kirikiri Cxdec 的「密钥块」（EncryptionControlBlock）：

- 4096 字节，即 1024 个 little-endian u32
- 通常内嵌在游戏的 ``xp3filter.tjs`` 中，或由运行时 hook 导出

本模块只负责「把文件读成合适的内存表示」，不做任何解密判断，
方便 CLI 与 GUI 共用同一套逻辑。
"""

from __future__ import annotations

import struct
from pathlib import Path

__all__ = ["CXDEC_BLOCK_SIZE", "load_key_file"]

#: Cxdec 密钥块字节数（1024 个 u32）
CXDEC_BLOCK_SIZE = 4096


def load_key_file(path: str | Path) -> list[int]:
    """读取密钥块文件，返回 1024 个 u32 小端整数的列表。

    参数
    ----
    path:
        二进制密钥块文件。

    异常
    ----
    ValueError:
        长度不是 4 的倍数，或不足一个完整密钥块。
    OSError:
        文件无法读取。
    """
    path = Path(path)
    raw = path.read_bytes()

    if not raw:
        raise ValueError("密钥块文件为空")
    if len(raw) % 4 != 0:
        raise ValueError(f"密钥块长度不是 4 的倍数: {len(raw)} 字节")
    if len(raw) < CXDEC_BLOCK_SIZE:
        raise ValueError(
            f"密钥块太小: {len(raw)} 字节（Cxdec 需要 {CXDEC_BLOCK_SIZE} 字节）"
        )

    count = len(raw) // 4
    return list(struct.unpack(f"<{count}I", raw))
