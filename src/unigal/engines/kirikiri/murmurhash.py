"""MurmurHash64B 实现（Steam Kirikiri Cxdec 文件名哈希）。

用于把文件名（UTF-16LE）哈希为 Cxdec 解密所用的 hash 值。
seed 固定为 0xEE6B27EB（KrKr 引擎约定）。
"""

from __future__ import annotations

import struct


def murmurhash64b(key_bytes: bytes, seed: int = 0xEE6B27EB) -> int:
    """MurmurHash64B。

    参数
    ----
    key_bytes:
        输入字节（通常为 UTF-16LE 编码的文件名）。
    seed:
        哈希种子，默认 0xEE6B27EB。
    """
    m = 0x5BD1E995
    r = 24
    length = len(key_bytes)
    h1 = (seed ^ length) & 0xFFFFFFFF
    h2 = 0

    data = key_bytes
    pos = 0
    while length >= 8:
        k1 = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        k1 = (k1 * m) & 0xFFFFFFFF
        k1 ^= k1 >> r
        k1 = (k1 * m) & 0xFFFFFFFF
        h1 = (h1 * m) & 0xFFFFFFFF
        h1 ^= k1
        length -= 4

        k2 = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        k2 = (k2 * m) & 0xFFFFFFFF
        k2 ^= k2 >> r
        k2 = (k2 * m) & 0xFFFFFFFF
        h2 = (h2 * m) & 0xFFFFFFFF
        h2 ^= k2
        length -= 4

    if length >= 4:
        k1 = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        k1 = (k1 * m) & 0xFFFFFFFF
        k1 ^= k1 >> r
        k1 = (k1 * m) & 0xFFFFFFFF
        h1 = (h1 * m) & 0xFFFFFFFF
        h1 ^= k1
        length -= 4

    if length == 3:
        h2 ^= data[pos + 2] << 16
        h2 ^= data[pos + 1] << 8
        h2 ^= data[pos]
        h2 = (h2 * m) & 0xFFFFFFFF
    elif length == 2:
        h2 ^= data[pos + 1] << 8
        h2 ^= data[pos]
        h2 = (h2 * m) & 0xFFFFFFFF
    elif length == 1:
        h2 ^= data[pos]
        h2 = (h2 * m) & 0xFFFFFFFF

    h1 ^= h2 >> 18
    h1 = (h1 * m) & 0xFFFFFFFF
    h2 ^= h1 >> 22
    h2 = (h2 * m) & 0xFFFFFFFF
    h1 ^= h2 >> 17
    h1 = (h1 * m) & 0xFFFFFFFF
    h2 ^= h1 >> 19
    h2 = (h2 * m) & 0xFFFFFFFF

    h = (h1 << 32) | h2
    return h & 0xFFFFFFFFFFFFFFFF


def file_name_hash(name: str) -> int:
    """文件名 -> Cxdec hash。

    文件名统一转为小写、正斜杠，再以 UTF-16LE 编码后哈希。
    """
    name = name.lower().replace("\\", "/")
    return murmurhash64b(name.encode("utf-16-le"))
