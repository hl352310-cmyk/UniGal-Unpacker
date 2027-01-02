"""HXV4 加密检测与提示。

HXV4 是 Kirikiri 的新一代内容保护，XP3 索引为 XP3v2（明文 zlib），
但顶层索引含 ``Hxv4`` chunk，且文件名被替换为 hash 字符串，文件内容
用 DripValue filter state 做 XOR。它与经典 Cxdec 是两套完全不同的机制。

本模块只做**检测与引导**：完整的静态恢复需要外部工具链（PE 资源 →
ChaCha8 → bootstrap DLL → FilterManagerDerive → drip_program.json），
详见 ``docs/HXV4.md``。检测到 HXV4 时会给出明确提示，避免用户误以为
是 Cxdec 而去寻找 xp3filter.tjs 密钥块。
"""

from __future__ import annotations

import mmap
import re
import struct
import zlib

HXV4_CHUNK = b"Hxv4"

#: HXV4 加密文件名的典型形态：32 位十六进制
_HASH_NAME = re.compile(r"^[0-9a-fA-F]{32}$")


def detect_hxv4(data: "bytes | mmap.mmap") -> bool:
    """检测 XP3 索引是否含 Hxv4 chunk。

    索引位于 header 的 index_offset；若是 XP3v2（0x80 包装），
    真索引偏移在其后 8 字节的 u64。返回 True 表示内容使用 HXV4 保护。
    ``data`` 可为字节串或 mmap 映射（GB 级封包不整包拷贝）。
    """
    if len(data) < 32 or data[:11] != b"XP3\r\n \n\x1a\x8b\x67\x01":
        return False
    idx = struct.unpack_from("<Q", data, 11)[0]
    if not 0 < idx < len(data):
        return False
    flag = data[idx]
    if flag == 0x80:
        if idx + 17 > len(data):
            return False
        idx = struct.unpack_from("<Q", data, idx + 9)[0]
        if not 0 < idx < len(data):
            return False
        flag = data[idx]
    if flag not in (0, 1):
        return False
    length = struct.unpack_from("<Q", data, idx + 1)[0]
    pos = idx + 9 + (8 if flag == 1 else 0)
    if pos + length > len(data):
        return False
    try:
        index = zlib.decompress(data[pos:pos + length]) if flag == 1 else bytes(data[pos:pos + length])
    except zlib.error:
        return False
    return HXV4_CHUNK in index[:4096]


def find_hxv4_descriptor(data: bytes) -> tuple[int, int, int] | None:
    """返回 ``(offset, size, flags)``，从 XP3 索引里提取 Hxv4 描述符。"""
    if len(data) < 32 or data[:11] != b"XP3\r\n \n\x1a\x8b\x67\x01":
        return None
    idx = struct.unpack_from("<Q", data, 11)[0]
    if not 0 < idx < len(data):
        return None
    flag = data[idx]
    if flag == 0x80:
        if idx + 17 > len(data):
            return None
        idx = struct.unpack_from("<Q", data, idx + 9)[0]
        if not 0 < idx < len(data):
            return None
        flag = data[idx]
    if flag not in (0, 1):
        return None
    length = struct.unpack_from("<Q", data, idx + 1)[0]
    pos = idx + 9 + (8 if flag == 1 else 0)
    if pos + length > len(data):
        return None
    try:
        index = zlib.decompress(data[pos:pos + length]) if flag == 1 else bytes(data[pos:pos + length])
    except zlib.error:
        return None
    cur = 0
    while cur + 12 <= len(index):
        tag = index[cur:cur + 4]
        size = struct.unpack_from("<Q", index, cur + 4)[0]
        body = index[cur + 12:cur + 12 + size]
        cur += 12 + size
        if tag == HXV4_CHUNK and len(body) >= 14:
            offset, hsize = struct.unpack_from("<QI", body, 0)
            hflags = struct.unpack_from("<H", body, 12)[0]
            return offset, hsize, hflags
    return None


def looks_like_hxv4_filename(name: str) -> bool:
    """判断条目名是否为 HXV4 替换后的 hash 文件名。"""
    stem = name.rsplit(".", 1)[0]
    return bool(_HASH_NAME.match(stem))
