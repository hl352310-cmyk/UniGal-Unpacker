"""``.owp`` 音频文件（整文件 XOR 0x39 混淆的 OGG Vorbis）。

真实样本 68 个，解码后均为标准 OGG（多个 OggS 页）。
这不是归档，而是单文件混淆；适配器把它当作「1 条目的归档」处理。
"""

from __future__ import annotations

XOR_KEY = 0x39
OGG_MAGIC = b"OggS"


class OwpError(ValueError):
    """OWP 文件格式错误。"""


def is_owp(data) -> bool:
    """首 4 字节异或后是 OggS 即认为是 OWP。"""
    head = bytes(data[:4]) if not isinstance(data, bytes) else data[:4]
    return len(head) == 4 and bytes(b ^ XOR_KEY for b in head) == OGG_MAGIC


def decode(data: bytes) -> bytes:
    """返回还原后的 OGG 数据。"""
    if not is_owp(data):
        raise OwpError("不是 OWP 文件（XOR 后不是 OggS）")
    return bytes(b ^ XOR_KEY for b in data)
