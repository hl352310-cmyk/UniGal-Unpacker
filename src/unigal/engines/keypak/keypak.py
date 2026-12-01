"""Key 社（VisualArts）PAK 归档解析。

Kanon / Harmonia Full HD Edition 等游戏使用，无 magic，靠结构一致性识别。
参考 GARbro ``ArcFormats/Key/ArcPAK.cs``（MIT）。

布局：
    0x00  u32  data_offset
    0x04  u32  file_count
    0x0C  u32  block_size
    0x21  u8   flags（bit1 = 索引带文件名）
    0x24  ...  扫描第一个等于 data_offset/block_size 的 u32 → 索引起点
    索引  (block_index u32, size u32) × count
    名字  flags&2 时，索引起点前 4 字节是 NULL 分隔的字符串表偏移
"""

from __future__ import annotations

import struct
from dataclasses import dataclass


class KeyPakError(ValueError):
    """Key PAK 格式错误。"""


@dataclass(frozen=True)
class KeyPakEntry:
    name: str
    offset: int
    size: int


@dataclass(frozen=True)
class KeyPakArchive:
    entries: list[KeyPakEntry]


def is_keypak(data) -> bool:
    """按结构一致性判断是否为 Key PAK。"""
    try:
        parse_keypak(data)
        return True
    except (KeyPakError, struct.error, IndexError, ValueError):
        return False


def parse_keypak(data) -> KeyPakArchive:
    total = len(data)
    if total < 0x28:
        raise KeyPakError("文件太短")
    data_offset, count = struct.unpack_from("<II", data, 0)
    block_size = struct.unpack_from("<I", data, 0x0C)[0]
    if not 0x24 < data_offset < total or not 0 < count < 100000:
        raise KeyPakError("data_offset 或文件数异常")
    if block_size == 0 or data_offset % block_size:
        raise KeyPakError("block_size 异常")
    first = data_offset // block_size

    idx = 0x24
    while idx + 4 <= data_offset:
        if struct.unpack_from("<I", data, idx)[0] == first:
            break
        idx += 4
    else:
        raise KeyPakError("未找到索引起点")

    flags = data[0x21]
    names: list[str] = []
    if flags & 2:
        if idx < 4:
            raise KeyPakError("名字表偏移缺失")
        names_offset = struct.unpack_from("<I", data, idx - 4)[0]
        if not 0 <= names_offset < total:
            raise KeyPakError("名字表偏移越界")
        pos = names_offset
        for _ in range(count):
            end = data.find(b"\0", pos)
            if end < 0:
                raise KeyPakError("名字表字符串未终止")
            names.append(bytes(data[pos:end]).decode("utf-8", errors="replace"))
            pos = end + 1
    else:
        names = [f"{i:05d}" for i in range(count)]

    entries: list[KeyPakEntry] = []
    for i in range(count):
        p = idx + i * 8
        if p + 8 > data_offset:
            raise KeyPakError("索引越界")
        block_index, size = struct.unpack_from("<II", data, p)
        offset = block_index * block_size
        if offset + size > total:
            raise KeyPakError(f"条目 {names[i]} 越界")
        entries.append(KeyPakEntry(name=names[i], offset=offset, size=size))
    return KeyPakArchive(entries)


def extract(data, entry: KeyPakEntry) -> bytes:
    """提取条目原始数据。"""
    return bytes(data[entry.offset:entry.offset + entry.size])
