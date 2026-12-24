r"""RealLive / NScripter NSA 归档解析。

实测格式（clannad ``arc.nsa`` / ``arc1.nsa``，2026-12-01）：

::

    header:  u16 count  + u8 flag + u8 key
    records: name(null-terminated) + ctype(u8)
             + offset(u32 BE) + packed_size(u32 BE) + original_size(u32 BE)
    data:    原始字节流（NSA 不压缩，packed == original）

count 是头 2 字节的 **big-endian u16**：

* ``arc.nsa``  头 ``a8 35 00 11`` -> 0xa835 = 43061
* ``arc1.nsa`` 头 ``09 8d 00 01`` -> 0x098d = 2445

两个真实样本都已验证：记录数、名字表终点（= 数据区起点）、
以及 offset 按 size 累加连续全部吻合。解析时仍两种字节序都试，
但以 big-endian 优先。

名字首字节可能被 key 编码（实测首条记录前多 1 字节），
解析时跳过开头非 ASCII 的字节，用 null 结尾定位名字。
ctype 为 0 表示无压缩；非零时按 NScripter 约定可能是 LZSS，
本模块暂按原始数据输出（clannad 样本全部为 0）。
"""

from __future__ import annotations

import mmap
import struct
from dataclasses import dataclass

#: 记录尾部长度：ctype(1) + offset(4) + packed(4) + original(4)
_TAIL_SIZE = 13


@dataclass(frozen=True)
class NsaEntry:
    """NSA 归档中的一个文件。"""

    name: str
    offset: int          # 相对数据区的偏移（加上 archive.names_end 得到绝对位置）
    size: int            # packed size
    original_size: int   # original size
    compression: int     # ctype，0 = 无压缩

    @property
    def compressed(self) -> bool:
        return self.original_size != self.size


@dataclass(frozen=True)
class NsaArchive:
    """解析后的 NSA 归档索引。"""

    count: int
    key: int
    endian: str          # "little" 或 "big"
    entries: tuple[NsaEntry, ...]
    names_end: int       # 名字表结束位置 = 数据区起点之前


class NsaError(ValueError):
    """NSA 格式无法解析。"""


def _is_name_start(b: int) -> bool:
    """名字首字节候选：ASCII 字母、数字、反斜杠或点。"""
    return 48 <= b <= 57 or 65 <= b <= 90 or 97 <= b <= 122 or b in (92, 46)


def _try_parse(
    data: bytes | mmap.mmap, count: int, key: int, endian: str
) -> NsaArchive | None:
    """用给定 count / 字节序解析，失败返回 None。"""
    total = len(data)
    pos = 4
    entries: list[NsaEntry] = []

    for _ in range(count):
        # 跳过名字前可能的 key 编码字节
        start = pos
        while start < total and not _is_name_start(data[start]):
            start += 1
        if start >= total:
            return None
        end = data.find(b"\x00", start, min(start + 256, total))
        if end < 0:
            return None

        raw_name = data[start:end]
        tail = end + 1
        if tail + _TAIL_SIZE > total:
            return None

        ctype = data[tail]
        off, packed, original = struct.unpack_from(">III", data, tail + 1)

        # 严格校验：ctype 只能是 0/1/2，offset/size 必须是非负且合理
        if ctype > 2:
            return None
        if off < 0 or packed < 0 or original < 0 or packed > total or original > total * 2:
            return None

        # 名字必须可打印（ASCII 或 Shift-JIS 高字节），否则说明已经读进数据区
        if not raw_name or any(b < 32 and b != 0 for b in raw_name):
            return None
        if sum(1 for b in raw_name if b < 32) > 0:
            return None

        name = raw_name.decode("ascii", errors="replace")
        name = name.replace("\\", "/")
        entries.append(NsaEntry(name, off, packed, original, ctype))
        pos = tail + _TAIL_SIZE

    # offset 必须按 size 累加连续（NSA 数据顺序 = 记录顺序）
    cursor = entries[0].offset
    for e in entries:
        if abs(e.offset - cursor) > 4096:  # 允许少量对齐间隙
            return None
        cursor = e.offset + e.size

    return NsaArchive(count, key, endian, tuple(entries), pos)


def parse_nsa(data: bytes | mmap.mmap) -> NsaArchive:
    """解析 NSA 归档索引。

    两种 count 字节序都尝试，取条目数多、且数据区起点合理的那个。
    """
    if len(data) < 8:
        raise NsaError("NSA 文件太短")

    key = data[3]
    # count 存于前 3 字节，第 4 字节是 key。两个文件的字节序不同：
    # arc.nsa 0x0035a8 (LE)，arc1.nsa 0x008d09 (BE)。
    # 用前 2 字节的两种字节序作为候选；第 3 字节 0x00 是高位。
    le_count = int.from_bytes(data[:2], "little")
    be_count = int.from_bytes(data[:2], "big")

    candidates: list[NsaArchive] = []
    for count, endian in ((le_count, "little"), (be_count, "big")):
        if count == 0 or count > 1_000_000:
            continue
        result = _try_parse(data, count, key, endian)
        if result is not None and result.entries:
            candidates.append(result)

    if not candidates:
        raise NsaError("无法解析 NSA 索引（两种字节序都失败）")

    # 数据区起点必须小于文件大小，且条目数合理
    valid = [c for c in candidates if c.names_end < len(data)]
    if not valid:
        raise NsaError("NSA 名字表超出文件范围")

    # 真实记录数 = 头 2 字节 big-endian（已由连续性校验确认）。
    # 优先选择与 BE count 匹配的候选；否则取 names_end 最靠后的。
    be_count = int.from_bytes(data[:2], "big")
    for c in valid:
        if c.count == be_count:
            return c
    valid.sort(key=lambda c: c.names_end, reverse=True)
    return valid[0]


def entry_offset(archive: NsaArchive, entry: NsaEntry) -> int:
    """计算条目在归档文件中的绝对偏移。"""
    return archive.names_end + entry.offset


def extract_entry(
    data: bytes | mmap.mmap, archive: NsaArchive, entry: NsaEntry
) -> bytes:
    """取回单个文件内容。

    NSA 不压缩，直接切片；ctype 非零时返回原始字节（后续可按扩展名处理）。
    """
    start = entry_offset(archive, entry)
    return bytes(data[start:start + entry.size])
