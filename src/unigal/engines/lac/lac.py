"""白色相簿2 的 LAC\\0 音频归档格式。

BGM.PAK / SE.PAK / VOICE.PAK 使用，载荷是无压缩的 OGG/WAV。

结构（参考 aigcdaily.cn 逆向文章 + codescv/wa2port 的 LacArchive.kt）：
    0x00  char[4] magic = "LAC\\0" (4C 41 43 00)
    0x04  u32     count
    count × 40 字节索引：
        0x00  u8[32] name_raw — 有效字节 XOR 0xFF，尾部填充是原始 0x00
        0x20  u32    size
        0x24  u32    offset（相对文件绝对偏移）
    之后是连续未压缩数据
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

MAGIC = b"LAC\x00"
ENTRY_SIZE = 40


class LacError(ValueError):
    """LAC 归档格式错误。"""


@dataclass(frozen=True)
class LacEntry:
    name: str
    offset: int
    size: int


@dataclass(frozen=True)
class LacArchive:
    entries: list[LacEntry]


def _decode_name(raw: bytes) -> str:
    # 关键：先在原始字节找第一个 0x00（因为 0x00 XOR 0xFF = 0xFF）
    end = raw.find(b"\x00")
    if end < 0:
        end = len(raw)
    return bytes(b ^ 0xFF for b in raw[:end]).decode("cp932", errors="replace")


def is_lac(data) -> bool:
    try:
        parse_lac(data)
        return True
    except (LacError, struct.error, ValueError, IndexError):
        return False


def parse_lac(data) -> LacArchive:
    total = len(data)
    if total < 8 or bytes(data[:4]) != MAGIC:
        raise LacError("不是 LAC 归档")
    count = struct.unpack_from("<I", data, 4)[0]
    if not 0 < count < 100000:
        raise LacError(f"条目数异常: {count}")
    index_end = 8 + count * ENTRY_SIZE
    if index_end > total:
        raise LacError("索引区越界")

    entries: list[LacEntry] = []
    for i in range(count):
        p = 8 + i * ENTRY_SIZE
        name = _decode_name(bytes(data[p:p + 32]))
        size, offset = struct.unpack_from("<II", data, p + 32)
        if offset + size > total:
            raise LacError(f"条目 {name} 越界")
        entries.append(LacEntry(name=name, offset=offset, size=size))
    return LacArchive(entries)


def extract(data, entry: LacEntry) -> bytes:
    """提取原始载荷（OGG/WAV，未压缩）。"""
    return bytes(data[entry.offset:entry.offset + entry.size])
