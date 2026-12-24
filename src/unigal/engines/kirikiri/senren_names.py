"""SenrenCxCrypt 加密文件名表恢复。

机制名说明：SenrenCxCrypt 是社区沿用的机制代号，与具体作品无关。
部分商业作品的 XP3 索引含 ``sen:`` / ``yuz:`` / ``dls:`` / ``cbg:`` chunk，
其中指向一张 zlib 压缩的 ``hnfn`` 记录表，保存 ``hash -> 原始文件名``。

每个 XP3 条目的 ``name`` 是 32 位 hex 字符串，而 ``adler32`` 就是这张表的 key。
恢复后可以把加密文件名还原成可读路径。

参考 GARbro ``YuzCrypt.cs`` 的 ``ReadYuzNames``。
"""

from __future__ import annotations

import io
import struct
import zlib

IDS = (b"sen:", b"yuz:", b"dls:", b"cbg:")


class SenrenNamesError(ValueError):
    """文件名表解析错误。"""


def find_names_descriptor(data: bytes) -> tuple[int, int, int] | None:
    """从 XP3 索引里找 ``sen:`` 等 chunk，返回 ``(offset, unpacked, size)``。"""
    if len(data) < 32 or data[:11] != b"XP3\r\n \n\x1a\x8b\x67\x01":
        return None
    idx = struct.unpack_from("<Q", data, 11)[0]
    flag = data[idx] if 0 <= idx < len(data) else None
    if flag == 0x80:
        if idx + 17 > len(data):
            return None
        idx = struct.unpack_from("<Q", data, idx + 9)[0]
        flag = data[idx] if 0 <= idx < len(data) else None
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
        if tag in IDS and len(body) >= 16:
            offset = struct.unpack_from("<Q", body, 0)[0]
            unpacked = struct.unpack_from("<I", body, 8)[0]
            size = struct.unpack_from("<I", body, 12)[0]
            return offset, unpacked, size
    return None


def recover_names(archive: bytes, descriptor: tuple[int, int, int]) -> dict[int, str]:
    """读取名字表，返回 ``{hash: 文件名}``。"""
    offset, unpacked, size = descriptor
    if offset < 0 or offset + size > len(archive):
        raise SenrenNamesError("名字表偏移越界")
    try:
        blob = zlib.decompress(archive[offset:offset + size])
    except zlib.error as exc:
        raise SenrenNamesError(f"名字表 zlib 解压失败: {exc}") from exc
    if len(blob) != unpacked:
        raise SenrenNamesError(f"名字表大小不符: {len(blob)} != {unpacked}")

    stream = io.BytesIO(blob)
    names: dict[int, str] = {}
    base = 0
    while stream.tell() + 14 <= len(blob):
        start = stream.tell()
        entry_size = struct.unpack("<q", stream.read(12)[4:])[0]  # sig(4) + size(8)
        if entry_size < 0:
            break
        h = struct.unpack("<I", stream.read(4))[0]
        name_size = struct.unpack("<h", stream.read(2))[0]
        if 0 < name_size and name_size * 2 <= entry_size - 6:
            names[h] = stream.read(name_size * 2).decode("utf-16-le", errors="replace")
        base = start + 12 + entry_size
        stream.seek(base)
    if not names:
        raise SenrenNamesError("名字表为空")
    names.setdefault(0, "startup.tjs")
    return names
