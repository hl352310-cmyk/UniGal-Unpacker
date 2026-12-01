r"""白色相簿2 KCAP PAK 归档解析与 LZSS 解压。

格式（参考 aigcdaily.cn 的逆向文章 + 6 个真实 pak 逐字节验证，2026-12-01）：

::

    header (16B):
      u32 magic      = "KCAP"
      u32 version    = 0x46136b56
      u32 total_hint = 全局文件数（跨 pak）
      u32 count      = 本包索引条数
    records: count 条，每条 44B:
      u32 flag       = 0 未压缩 / 1 压缩
      name(24B)      = null-terminated，Shift-JIS 编码
      u32 crc
      u32 unknown
      u32 offset     = 相对文件头的绝对偏移
      u32 length     = 数据区长度（含压缩头 8B）
    data: 条目数据
      未压缩: 原始 length 字节
      压缩:   u32 packed_size(=length) + u32 original_size + LZSS 流

LZSS：4096 字节环形 buffer，flag 从低位到高位；
flag=1 读一个字面量，flag=0 读 2 字节 backref：
12 位 buffer 位置 + 4 位长度，实际复制 (nibble + 3) 字节。

注：末尾可能有一条损坏的目录项（flag 非 0/1），解析时跳过。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

MAGIC = b"KCAP"
_HEADER_SIZE = 16
_RECORD_SIZE = 44
_NAME_SIZE = 24
_WINDOW = 4096


class PakError(ValueError):
    """PAK 格式无法解析。"""


@dataclass(frozen=True)
class PakEntry:
    name: str
    offset: int
    packed_size: int       # 数据区长度（含压缩头）
    original_size: int     # 解压后大小；未压缩时等于 packed_size
    crc: int
    compressed: bool

    @property
    def needs_decompress(self) -> bool:
        return self.compressed


@dataclass(frozen=True)
class PakArchive:
    version: int
    total_hint: int
    entries: tuple[PakEntry, ...]


def parse_pak(data) -> PakArchive:
    """解析 KCAP 归档索引。"""
    if len(data) < _HEADER_SIZE:
        raise PakError("PAK 文件太短")
    if bytes(data[:4]) != MAGIC:
        raise PakError(f"不是 KCAP 格式: {bytes(data[:4])!r}")

    version, total, count = struct.unpack_from("<III", data, 4)
    if count == 0 or count > 1_000_000:
        raise PakError(f"记录数异常: {count}")

    entries: list[PakEntry] = []
    for i in range(count):
        p = _HEADER_SIZE + i * _RECORD_SIZE
        if p + _RECORD_SIZE > len(data):
            break

        flag, = struct.unpack_from("<I", data, p)
        if flag not in (0, 1):
            continue  # 损坏的尾部目录项

        raw_name = bytes(data[p + 4:p + 4 + _NAME_SIZE])
        name_bytes = raw_name.split(b"\x00", 1)[0]
        if not name_bytes:
            continue

        # 白色相簿2 用 Shift-JIS 文件名；cp932 兼容 SJIS，gbk 兜底中文版
        try:
            name = name_bytes.decode("cp932")
        except UnicodeDecodeError:
            name = name_bytes.decode("gbk", errors="replace")
        name = name.replace("\\", "/")

        crc, _unknown, off, length = struct.unpack_from("<IIII", data, p + 28)
        if length == 0 or off + length > len(data):
            continue

        if flag == 1:
            if length < 8:
                continue
            # 压缩头：第一个 u32 = LZSS 流长度，第二个 u32 = 解压后大小。
            # 白色相簿2 存在两种索引约定：
            #   - packed_hdr == length        （length 只算 LZSS 流，头在流之前）
            #   - packed_hdr == length - 8    （length 含 8 字节压缩头）
            # 两种情况下数据区都是 data[off:off+length]，解压时跳过前 8 字节。
            packed_hdr, original_size = struct.unpack_from("<II", data, off)
            if original_size == 0 or packed_hdr not in (length, length - 8):
                continue
            packed_size = length
        else:
            original_size = packed_size = length

        entries.append(PakEntry(
            name, off, packed_size, original_size, crc, flag == 1
        ))

    if not entries:
        raise PakError("KCAP 中没有有效条目")

    return PakArchive(version, total, tuple(entries))


class PakDecompressError(ValueError):
    """LZSS 解压失败。"""


def _decompress_lzss_py(data: bytes, expected: int) -> bytes:
    """纯 Python LZSS 解压（参考实现）。"""
    out = bytearray()
    window = bytearray(_WINDOW)
    wpos = 0
    pos = 0
    flags = 0
    bit = 0

    while pos < len(data) and len(out) < expected:
        if bit == 0:
            flags = data[pos]
            pos += 1
            bit = 8

        if flags & 1:
            if pos >= len(data):
                break
            b = data[pos]
            pos += 1
            out.append(b)
            window[wpos] = b
            wpos = (wpos + 1) & (_WINDOW - 1)
        else:
            if pos + 1 >= len(data):
                break
            b0, b1 = data[pos], data[pos + 1]
            pos += 2
            src = (b0 << 4) | (b1 >> 4)
            count = (b1 & 0x0F) + 3
            for k in range(count):
                b = window[(src + k) & (_WINDOW - 1)]
                out.append(b)
                window[wpos] = b
                wpos = (wpos + 1) & (_WINDOW - 1)

        flags >>= 1
        bit -= 1

    if len(out) != expected:
        raise PakDecompressError(
            f"解压长度不符: 期望 {expected}, 实际 {len(out)}"
        )
    return bytes(out)


# numba 可选加速：LZSS 循环逐字节依赖，但 JIT 后比纯 Python 快约 20 倍
try:                                          # pragma: no cover - 取决于环境
    from numba import njit as _njit

    @_njit(cache=True, nogil=True)
    def _decompress_lzss_jit(data, expected, out, window):  # pragma: no cover - JIT 代码不被行追踪
        pos = 0        # 输入流位置
        opos = 0       # 输出位置
        wpos = 0       # 环形 buffer 写位置
        flags = 0
        bit = 0
        n = len(data)
        while pos < n and opos < expected:
            if bit == 0:
                flags = data[pos]
                pos += 1
                bit = 8
            if flags & 1:
                if pos >= n:
                    break
                b = data[pos]
                pos += 1
                out[opos] = b
                opos += 1
                window[wpos] = b
                wpos = (wpos + 1) & 0xFFF
            else:
                if pos + 1 >= n:
                    break
                b0 = data[pos]
                b1 = data[pos + 1]
                pos += 2
                src = (b0 << 4) | (b1 >> 4)
                count = (b1 & 0x0F) + 3
                for k in range(count):
                    b = window[(src + k) & 0xFFF]
                    out[opos] = b
                    opos += 1
                    if opos >= expected:
                        break
                    window[wpos] = b
                    wpos = (wpos + 1) & 0xFFF
            flags >>= 1
            bit -= 1
        return opos

    _HAS_NUMBA = True
except ImportError:                           # pragma: no cover - 取决于环境
    _HAS_NUMBA = False


def decompress_lzss(data: bytes, expected: int) -> bytes:
    """解压白色相簿2 的 LZSS 流（自动选择 JIT / 纯 Python 路径）。"""
    if _HAS_NUMBA:                            # pragma: no cover - CI 无 numba
        import numpy as np
        out = np.empty(expected, dtype=np.uint8)
        window = np.zeros(_WINDOW, dtype=np.uint8)
        n = _decompress_lzss_jit(data, expected, out, window)
        if n != expected:
            raise PakDecompressError(
                f"解压长度不符: 期望 {expected}, 实际 {n}"
            )
        return out.tobytes()
    return _decompress_lzss_py(data, expected)


def extract_entry(data, entry: PakEntry, *, decompress: bool = True) -> bytes:
    """返回条目内容。

    ``decompress=True``（默认）时自动解压；压缩条目若解压失败，
    回退返回原始字节，避免单条损坏导致整个包失败。
    """
    raw = bytes(data[entry.offset:entry.offset + entry.packed_size])
    if not entry.compressed or not decompress:
        return raw
    try:
        return decompress_lzss(raw[8:], entry.original_size)
    except PakDecompressError:
        return raw
