"""YU-RIS YPF 封包格式解析器。

YPF 格式（版本 0x1E1）：
  头部: magic(4) + version(4) + filecount(4) + index_end(4) + padding(16)
  索引条目(从 0x20 起):
    nameHash(4) + name_len(1, 加密) + name(name_len, XOR 0xFF)
    + filetype(1) + compress(1)
    + orig_len(4) + comp_len(4) + offset(4) + extra(4) + crc(4)
  数据区从 index_end 起，offset 为绝对偏移。

文件名长度字节：XOR 0xFF 后需查对称交换表（含 0x06<->0x35 等
公开资料缺失的映射，否则日文文件名会解析错位）。
"""

from __future__ import annotations

import mmap
import struct
import zlib
from dataclasses import dataclass

#: YPF 文件头 magic
MAGIC = b"YPF\x00"

#: 文件名长度字节查表（XOR 0xFF 后查表，对称交换）
LEN_TABLE = {
    0x06: 0x35, 0x35: 0x06,
    0x09: 0x0B, 0x0B: 0x09,
    0x0C: 0x10, 0x10: 0x0C,
    0x0D: 0x13, 0x13: 0x0D,
    0x11: 0x19, 0x19: 0x11,
    0x15: 0x1B, 0x1B: 0x15,
    0x1C: 0x1E, 0x1E: 0x1C,
    0x20: 0x23, 0x23: 0x20,
    0x26: 0x29, 0x29: 0x26,
    0x2C: 0x2F, 0x2F: 0x2C,
    0x2E: 0x32, 0x32: 0x2E,
}

#: filetype -> 扩展名映射
FILETYPE = {
    0: "ybn", 1: "bmp", 2: "png", 3: "jpg", 4: "gif",
    5: "avi", 6: "wav", 7: "ogg", 8: "psd", 9: "ycg", 10: "psb",
}


def _dec_len(lb: int) -> int:
    """解密文件名长度字节。"""
    v = lb ^ 0xFF
    return LEN_TABLE.get(v, v)


@dataclass
class YpfEntry:
    """YPF 索引中的单个条目。"""

    name: bytes          # 原始（已解密）文件名字节
    filetype: int        # 文件类型编号
    compressed: int      # 是否压缩（1=zlib）
    orig_len: int        # 原始大小
    comp_len: int        # 归档内大小
    offset: int          # 数据区绝对偏移
    extra: int           # 额外字段
    crc: int             # CRC

    @property
    def extension(self) -> str:
        return FILETYPE.get(self.filetype, "bin")

    @property
    def decoded_name(self) -> str:
        """解码文件名（YU-RIS 默认 CP932/Shift-JIS）。"""
        try:
            return self.name.decode("cp932")
        except UnicodeDecodeError:
            return self.name.decode("cp932", errors="replace")


def is_ypf(data: bytes | mmap.mmap) -> bool:
    """判断字节流是否为 YPF 封包。"""
    return data[:4] == MAGIC


def parse_ypf(data: bytes | mmap.mmap) -> tuple[list[YpfEntry], int]:
    """解析 YPF 数据，返回 (条目列表, 数据区起始偏移)。"""
    if not is_ypf(data):
        raise ValueError("不是有效的 YPF 文件")

    filecount = struct.unpack("<I", data[8:12])[0]
    index_end = struct.unpack("<I", data[12:16])[0]

    entries: list[YpfEntry] = []
    pos = 0x20
    for _ in range(filecount):
        if pos >= index_end:
            break
        _name_hash = struct.unpack("<I", data[pos:pos + 4])[0]
        pos += 4
        lb = data[pos]
        pos += 1
        name_len = _dec_len(lb)
        name = bytes(b ^ 0xFF for b in data[pos:pos + name_len])
        pos += name_len
        ft = data[pos]
        pos += 1
        comp = data[pos]
        pos += 1
        olen = struct.unpack("<I", data[pos:pos + 4])[0]
        pos += 4
        clen = struct.unpack("<I", data[pos:pos + 4])[0]
        pos += 4
        off = struct.unpack("<I", data[pos:pos + 4])[0]
        pos += 4
        extra = struct.unpack("<I", data[pos:pos + 4])[0]
        pos += 4
        crc = struct.unpack("<I", data[pos:pos + 4])[0]
        pos += 4
        entries.append(
            YpfEntry(name, ft, comp, olen, clen, off, extra, crc)
        )

    return entries, index_end


def extract_entry(data: bytes | mmap.mmap, entry: YpfEntry) -> tuple[bytes, bool]:
    """提取单个条目的数据，返回 (原始字节, 是否解压)。"""
    raw = data[entry.offset:entry.offset + entry.comp_len]
    if entry.compressed == 1:
        # zlib 压缩
        for wbits in (15, -15):  # 标准 zlib 与裸 deflate
            try:
                return zlib.decompress(raw, wbits), True
            except zlib.error:
                continue
        # 解压失败，返回原始字节
        return raw, True
    return raw, False
