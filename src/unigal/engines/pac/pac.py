"""PAC 归档格式（Totsugeki Love Heart / 次元错位恋人）。

格式（实测 17 个样本包，含 voice.pac 22135 条目）：

    offset 0:   "PAC\\0" magic
    offset 4:   u32 版本/标志（通常为 0）
    offset 8:   u32 文件数 N
    offset 12:  2000 字节保留区（全零）
    offset 2012: N+1 条索引，每条 40 字节：
                 name[32]（Shift-JIS，NUL 填充）
                 u32 pos（数据绝对偏移）
                 u32 size
                 第 0 条是伪条目（name 非文件名，pos=N，size=0）
    offset 2012+(N+1)*40: 数据区（原始字节，部分条目可能额外加密）

数据未经压缩；pos/size 均相对文件起点。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

MAGIC = b"PAC "  # 0x50414320，第四字节是空格不是 NUL
HEADER_SIZE = 2012
ENTRY_SIZE = 40
NAME_SIZE = 32


class PacError(ValueError):
    pass


@dataclass(frozen=True)
class PacEntry:
    name: str
    offset: int
    size: int


@dataclass(frozen=True)
class PacArchive:
    entries: tuple[PacEntry, ...]


def is_pac(data) -> bool:
    if len(data) < HEADER_SIZE:
        return False
    try:
        parse_pac(data)
        return True
    except (PacError, struct.error, ValueError):
        return False


def parse_pac(data) -> PacArchive:
    if bytes(data[:4]) != MAGIC:
        raise PacError("不是 PAC 归档")
    if len(data) < HEADER_SIZE:
        raise PacError("PAC 头不完整")
    n = struct.unpack_from("<I", data, 8)[0]
    if n == 0 or n > 1_000_000:
        raise PacError(f"PAC 条目数异常: {n}")
    end = HEADER_SIZE + (n + 1) * ENTRY_SIZE
    if end > len(data):
        raise PacError("PAC 索引越界")

    entries = []
    for i in range(1, n + 1):  # 跳过第 0 条伪条目
        off = HEADER_SIZE + i * ENTRY_SIZE
        chunk = bytes(data[off:off + ENTRY_SIZE])
        raw_name = chunk[:NAME_SIZE].split(b"\0", 1)[0]
        if not raw_name:
            continue
        try:
            name = raw_name.decode("shift_jis")
        except UnicodeDecodeError:
            name = raw_name.decode("latin-1")
        pos, size = struct.unpack_from("<II", chunk, NAME_SIZE)
        if pos + size > len(data):
            raise PacError(f"PAC 条目 {name} 越界: {pos}+{size} > {len(data)}")
        entries.append(PacEntry(name, pos, size))

    return PacArchive(tuple(entries))


def extract_entry(data, entry: PacEntry) -> bytes:
    return bytes(data[entry.offset:entry.offset + entry.size])
