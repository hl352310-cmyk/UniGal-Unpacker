"""Kirikiri XP3 封包格式解析器（未加密版）。

XP3 格式（未加密）：
    头部: magic(11) + index_size(u64 LE)
    索引: zlib 压缩的 chunk 序列
    数据: 文件内容按索引偏移存放

索引 chunk 结构（每个 chunk）：
    magic(4) + chunk_size(u64 LE) + 数据(chunk_size 字节)

    - "File"  chunk: 文件名（UTF-16LE，NUL 结尾）
    - "info"  chunk: flags(4) + orig_size(u64) + comp_size(u64) + 文件名(UTF-16LE)
    - "segm"  chunk: bZlib(4) + offset(u64) + orig_size(u64) + comp_size(u64)（可多个）
    - "adlr"  chunk: adler32(4)
    - "time"  chunk: 时间戳(u64)

参考：Krkr 官方 XP3 文档、xp3tools。
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

#: XP3 文件头 magic（8 字节）
MAGIC = b"XP3\r\n \n\x1a"

#: chunk magic 常量
CHUNK_FILE = b"File"
CHUNK_INFO = b"info"
CHUNK_SEGM = b"segm"
CHUNK_ADLR = b"adlr"
CHUNK_TIME = b"time"


@dataclass
class Xp3Segment:
    """文件的一个数据分段。"""

    offset: int          # 数据区绝对偏移
    orig_size: int       # 原始（解压后）大小
    comp_size: int       # 压缩大小
    compressed: bool     # 是否压缩


@dataclass
class Xp3Entry:
    """索引中的一个文件。"""

    name: str                     # 文件路径（UTF-16LE 解码）
    segments: list[Xp3Segment] = field(default_factory=list)
    adler32: int = 0              # adler32 校验值
    timestamp: int = 0            # 时间戳

    @property
    def orig_size(self) -> int:
        return sum(s.orig_size for s in self.segments)

    @property
    def comp_size(self) -> int:
        return sum(s.comp_size for s in self.segments)


def is_xp3(data: bytes) -> bool:
    """判断字节流是否为 XP3 封包。"""
    return data[:len(MAGIC)] == MAGIC


def _read_utf16le(data: bytes, offset: int) -> tuple[str, int]:
    """读取 UTF-16LE 字符串（NUL 结尾），返回 (字符串, 新偏移)。"""
    end = offset
    while end + 1 < len(data) and not (data[end] == 0 and data[end + 1] == 0):
        end += 2
    raw = data[offset:end]
    return raw.decode("utf-16-le", errors="replace"), end + 2


def _parse_index(index_data: bytes) -> list[Xp3Entry]:
    """解析解压后的索引数据，返回文件条目列表。"""
    entries: list[Xp3Entry] = []
    current: Xp3Entry | None = None
    pos = 0
    size = len(index_data)

    while pos + 8 <= size:
        magic = index_data[pos:pos + 4]
        chunk_size = struct.unpack("<Q", index_data[pos + 4:pos + 12])[0]
        pos += 12
        chunk_data = index_data[pos:pos + chunk_size]
        pos += chunk_size

        if magic == CHUNK_FILE:
            # 新文件开始：文件名
            name, _ = _read_utf16le(chunk_data, 0)
            if current is not None:
                entries.append(current)
            current = Xp3Entry(name=name)

        elif magic == CHUNK_INFO:
            # flags(4) + orig_size(8) + comp_size(8) + 文件名
            if len(chunk_data) >= 20:
                flags = struct.unpack("<I", chunk_data[0:4])[0]
                orig_size = struct.unpack("<Q", chunk_data[4:12])[0]
                comp_size = struct.unpack("<Q", chunk_data[12:20])[0]
                name, _ = _read_utf16le(chunk_data, 20)
                if current is None:
                    current = Xp3Entry(name=name)
                elif name:
                    current.name = name

        elif magic == CHUNK_SEGM:
            # bZlib(4) + offset(8) + orig_size(8) + comp_size(8)，可多个
            seg_pos = 0
            while seg_pos + 28 <= len(chunk_data):
                bzlib = struct.unpack("<I", chunk_data[seg_pos:seg_pos + 4])[0]
                offset = struct.unpack("<Q", chunk_data[seg_pos + 4:seg_pos + 12])[0]
                orig_size = struct.unpack("<Q", chunk_data[seg_pos + 12:seg_pos + 20])[0]
                comp_size = struct.unpack("<Q", chunk_data[seg_pos + 20:seg_pos + 28])[0]
                if current is not None:
                    current.segments.append(
                        Xp3Segment(
                            offset=offset,
                            orig_size=orig_size,
                            comp_size=comp_size,
                            compressed=(bzlib & 0x7) == 1,
                        )
                    )
                seg_pos += 28

        elif magic == CHUNK_ADLR:
            if len(chunk_data) >= 4 and current is not None:
                current.adler32 = struct.unpack("<I", chunk_data[0:4])[0]

        elif magic == CHUNK_TIME:
            if len(chunk_data) >= 8 and current is not None:
                current.timestamp = struct.unpack("<Q", chunk_data[0:8])[0]

        # 未知 chunk 跳过

    if current is not None:
        entries.append(current)

    return entries


def parse_xp3(data: bytes) -> tuple[list[Xp3Entry], int]:
    """解析 XP3 数据，返回 (条目列表, 数据区起始偏移)。

    数据区起始偏移 = 头部(8) + index_size字段(8) + 索引数据长度。
    """
    if not is_xp3(data):
        raise ValueError("不是有效的 XP3 文件")

    index_size = struct.unpack("<Q", data[8:16])[0]
    index_comp = data[16:16 + index_size]

    # 索引为 zlib 压缩
    try:
        index_data = zlib.decompress(index_comp)
    except zlib.error as e:
        raise ValueError(f"XP3 索引解压失败（可能已加密）: {e}") from e

    entries = _parse_index(index_data)
    data_start = 16 + index_size
    return entries, data_start


def extract_entry(data: bytes, entry: Xp3Entry) -> bytes:
    """提取并还原单个文件的完整内容。"""
    parts: list[bytes] = []
    for seg in entry.segments:
        raw = data[seg.offset:seg.offset + seg.comp_size]
        if seg.compressed:
            raw = zlib.decompress(raw)
        parts.append(raw)
    return b"".join(parts)
