"""Kirikiri XP3 封包格式解析器（未加密版）。

XP3 格式（未加密）：
    头部: magic(11) + index_offset(u64 LE)
    索引包装有两种变体：

    v1（XP3v1）：位于 index_offset，``u8 flag + u64 长度 [+ u64 原长]``；
               flag=0 为裸 chunk 流，flag=1 为 zlib 压缩。
    v2（XP3v2 / KiriKiriZ）：头部 magic 后依次是 index_offset(u64)、
               version(u32=1)、table_size(u64)、flags(u8)。
               index_offset 处首字节为 0x80（兼容标志），随后 8 字节是
               table_size，**真正的索引偏移在 0x80+8 之后的 u64**。
               真索引处是 ``u8 flag + u64 压缩长 + u64 原长 + 数据``，
               通常是 zlib 压缩，**不加密**。

⚠️ 早期版本把头部当成 ``magic(8) + index_size``，导致索引偏移整体读错，
真实封包一律被误判为「加密」。之后又发现 v2 的 0x80 被误判为加密标志，
导致数十个真实封包被错误标记为「需密钥」。
实际这些封包索引完全明文，只是多了一层 KiriKiriZ 包装。

真正的 Cxdec 加密是另一回事：文件内容会被 XOR，那才需要密钥块。

索引 chunk 结构（每个 chunk）：
    magic(4) + chunk_size(u64 LE) + 数据(chunk_size 字节)

    - "File"  chunk: 文件名（UTF-16LE，NUL 结尾）
    - "info"  chunk: flags(4) + orig_size(u64) + comp_size(u64) + 文件名(UTF-16LE)
              （flags bit31=0x80000000 为受保护条目，HXV4 内容解密以此为准）
    - "segm"  chunk: bZlib(4) + offset(u64) + orig_size(u64) + comp_size(u64)（可多个）
    - "adlr"  chunk: adler32(4)
    - "time"  chunk: 时间戳(u64)

参考：Krkr 官方 XP3 文档、xp3tools。
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field

#: XP3 文件头 magic（11 字节）；后面紧跟 u64 索引偏移
MAGIC = b"XP3\r\n \n\x1a\x8b\x67\x01"

#: 头部长度 = magic(11) + 索引偏移(8)
HEADER_SIZE = len(MAGIC) + 8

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
    #: info chunk 的原始 flags（bit31 = 0x80000000 受保护；HXV4 以此区分
    #: 加密条目与版权警告诱饵条目，见 hxv4.py）
    flags: int = 0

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


def _decode_name(chunk: bytes, offset: int, name_len: int) -> str:
    """解析文件名。

    XP3 的 ``name_len`` 字段单位不统一：krkrz 写的是**字符数**（要 ×2 才是字节），
    但也有实现写字节数。用「×2 是否放得下」来判定。
    """
    room = len(chunk) - offset
    if name_len <= 0 or room <= 0:
        return ""
    nbytes = name_len * 2 if name_len * 2 <= room else name_len
    raw = chunk[offset:offset + nbytes]
    return raw.decode("utf-16-le", errors="replace").rstrip("\x00")


def _fill_entry(entry: Xp3Entry, body: bytes) -> None:
    """解析 ``File`` chunk 的内部 chunk 流，填充条目信息。"""
    pos = 0
    parsed_any = False
    while pos + 12 <= len(body):
        magic = body[pos:pos + 4]
        chunk_size = struct.unpack_from("<Q", body, pos + 4)[0]
        data = body[pos + 12:pos + 12 + chunk_size]
        pos += 12 + chunk_size
        parsed_any = True

        if magic == CHUNK_INFO:
            if len(data) >= 4:
                entry.flags = struct.unpack_from("<I", data, 0)[0]
            if len(data) >= 22:
                name_len = struct.unpack_from("<H", data, 20)[0]
                entry.name = _decode_name(data, 22, name_len)
            else:
                entry.name, _ = _read_utf16le(data, 0)

        elif magic == CHUNK_SEGM:
            seg_pos = 0
            while seg_pos + 28 <= len(data):
                bzlib = struct.unpack_from("<I", data, seg_pos)[0]
                offset = struct.unpack_from("<Q", data, seg_pos + 4)[0]
                orig_size = struct.unpack_from("<Q", data, seg_pos + 12)[0]
                comp_size = struct.unpack_from("<Q", data, seg_pos + 20)[0]
                entry.segments.append(
                    Xp3Segment(
                        offset=offset,
                        orig_size=orig_size,
                        comp_size=comp_size,
                        compressed=(bzlib & 0x7) == 1,
                    )
                )
                seg_pos += 28

        elif magic == CHUNK_ADLR:
            if len(data) >= 4:
                entry.adler32 = struct.unpack_from("<I", data, 0)[0]

        elif magic == CHUNK_TIME:
            if len(data) >= 8:
                entry.timestamp = struct.unpack_from("<Q", data, 0)[0]

    # 兼容简化变体：File chunk 里直接放文件名，没有内层 chunk
    if not parsed_any or not entry.name:
        name, _ = _read_utf16le(body, 0)
        if name:
            entry.name = name


def _parse_index(index_data: bytes) -> list[Xp3Entry]:
    """解析索引 chunk 流，返回文件条目列表。

    顶层是若干 ``File`` chunk，每个内部再嵌 ``info`` / ``segm`` / ``adlr`` / ``time``。
    """
    entries: list[Xp3Entry] = []
    pos = 0
    size = len(index_data)

    while pos + 12 <= size:
        magic = index_data[pos:pos + 4]
        chunk_size = struct.unpack_from("<Q", index_data, pos + 4)[0]
        body = index_data[pos + 12:pos + 12 + chunk_size]
        pos += 12 + chunk_size

        if magic == CHUNK_FILE:
            entry = Xp3Entry(name="")
            _fill_entry(entry, body)
            entries.append(entry)
        # 顶层其他 chunk（info/segm 平铺的旧变体）单独处理
        elif magic in (CHUNK_INFO, CHUNK_SEGM):
            if entries:
                _fill_entry(entries[-1], magic + struct.pack("<Q", chunk_size) + body)

    return entries


def parse_xp3(data: bytes) -> tuple[list[Xp3Entry], int]:
    """解析 XP3 索引，返回 ``(条目列表, 数据区起始偏移)``。

    自动识别 XP3v1 与 XP3v2（KiriKiriZ）：v2 的 0x80 只是兼容标志，
    真索引偏移在其后 8 字节的 u64 中。两种变体的索引本身都不加密。
    """
    if not is_xp3(data):
        raise ValueError("不是有效的 XP3 文件")
    if len(data) < HEADER_SIZE:
        raise ValueError("XP3 头部不完整")

    index_offset = struct.unpack_from("<Q", data, len(MAGIC))[0]
    if not 0 < index_offset < len(data):
        raise ValueError(f"XP3 索引偏移非法: {index_offset}（文件 {len(data)} 字节）")

    flag = data[index_offset]
    if flag == 0x80:
        # XP3v2 / KiriKiriZ：真索引偏移在 0x80 + 8 字节 table_size 之后
        if index_offset + 17 > len(data):
            raise ValueError("XP3v2 索引包装不完整")
        index_offset = struct.unpack_from("<Q", data, index_offset + 9)[0]
        if not 0 < index_offset < len(data):
            raise ValueError(f"XP3v2 真索引偏移非法: {index_offset}")
        flag = data[index_offset]

    if flag not in (0, 1):
        raise ValueError(
            f"XP3 索引标志异常: 0x{flag:02x}（可能已加密，需密钥）"
        )

    length = struct.unpack_from("<Q", data, index_offset + 1)[0]
    pos = index_offset + 9

    if flag == 0:
        # 裸 chunk 流
        index_data = bytes(data[pos:pos + length])
        data_start = pos + length
    else:
        # zlib 压缩，前面还有一个 u64 原始长度
        pos += 8
        try:
            index_data = zlib.decompress(bytes(data[pos:pos + length]))
        except zlib.error as e:
            raise ValueError(f"XP3 索引解压失败（可能已加密）: {e}") from e
        data_start = pos + length

    entries = _parse_index(index_data)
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
