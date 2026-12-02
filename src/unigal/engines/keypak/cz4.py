"""Key 社（VisualArts）CZ 系列压缩图片解码。

Harmonia Full HD Edition / Kanon 等游戏的 PAK 内条目是 ``CZ4\0`` 图片，
此前适配器原样写出，导致文件没有扩展名且无法用图片查看器打开。

支持 CZ0 / CZ1 / CZ2 / CZ3 / CZ4。算法参考 GARbro ``ArcFormats/Key/ImageCZ.cs``
（Copyright (C) 2019 morkt，MIT License），用 Python 重写，无外部依赖。

格式概要
--------
    0x00  4 字节 magic ``CZ{0-4}\\0``
    0x04  u32 头部长度（通常 0x24）
    0x08  u16 宽度
    0x0A  u16 高度
    0x0C  u16 位深（8 或 32）
    0x10  i16 offset_x（头部长度 > 0x18 时存在）
    0x12  i16 offset_y
    头部之后（8bit 时先有 0x100 项 RGBA 调色板）：
    CZ1-CZ4 有分块表：u32 块数，然后每块 (u32 packed_words, u32 unpacked_size)。
    各块数据是双字节 LZSS 压缩流。

CZ4 在 LZSS 之后还有 RGB / alpha 分离的逐行 delta 滤波，输出 BGRA。
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass


class CzError(ValueError):
    """CZ 图片格式错误或解码失败。"""


MAGICS = (b"CZ0\x00", b"CZ1\x00", b"CZ2\x00", b"CZ3\x00", b"CZ4\x00")


@dataclass(frozen=True)
class CzImage:
    """解码后的图像。"""

    width: int
    height: int
    rgba: bytes
    version: int


def is_cz(data: bytes | memoryview) -> bool:
    """判断数据是否是支持的 CZ 图片（只看头部）。"""
    return len(data) >= 16 and bytes(data[:4]) in MAGICS


def _offset(buf: bytes, src: int) -> int:
    """CZ1 LZSS 回溯偏移（双字节 word 编码）。"""
    return ((buf[src] | (buf[src + 1] << 8)) - 0x101) * 2


class _Lzss:
    """CZ1 双字节 LZSS 解压器（带重复块缓存）。"""

    def __init__(self) -> None:
        self.out = bytearray()
        self.cache: dict[int, tuple[int, int]] = {}

    def _copy_one(self, buf: bytes, src: int) -> int:
        """解出单个字节；用迭代避免深链递归爆栈。"""
        while True:
            if src + 1 >= len(buf):
                raise CzError("LZSS 单字节引用越界")
            if buf[src + 1] == 0:
                return buf[src]
            off = _offset(buf, src)
            if off == src:
                return 0
            src = off

    def _copy_range(self, buf: bytes, src: int) -> int:
        cached = self.cache.get(src)
        if cached is not None:
            start, length = cached
            # CopyOverlapped：源与目标都在 self.out 内，必须按字节复制
            # 才能正确处理重叠区间
            chunk = bytes(self.out[start:start + length])
            self.out.extend(chunk)
            return length

        start = len(self.out)
        if src + 3 >= len(buf):
            raise CzError("LZSS 块引用越界")

        if buf[src + 1] == 0:
            self.out.append(buf[src])
        else:
            off = _offset(buf, src)
            if off == src:
                self.out.append(0)
            else:
                self._copy_range(buf, off)

        if buf[src + 3] == 0:
            self.out.append(buf[src + 2])
        else:
            off2 = _offset(buf, src + 2)
            if off2 == src:
                self.out.append(self.out[start])
            else:
                self.out.append(self._copy_one(buf, off2))

        length = len(self.out) - start
        self.cache[src] = (start, length)
        return length

    def decompress(self, data: bytes, pos: int,
                   parts: list[tuple[int, int]]) -> bytes:
        for packed_words, expected in parts:
            packed = packed_words * 2
            part = data[pos:pos + packed]
            if len(part) < packed:
                raise CzError("CZ 分块数据被截断")
            pos += packed
            self.cache = {}
            before = len(self.out)
            j = 0
            limit = len(part) - 1
            while j < limit:
                if part[j + 1] == 0:
                    self.out.append(part[j])
                else:
                    off = _offset(part, j)
                    if off < 0 or off + 3 >= len(part):
                        raise CzError("LZSS 回溯偏移越界")
                    self._copy_range(part, off)
                j += 2
            produced = len(self.out) - before
            if produced != expected:
                raise CzError(
                    f"CZ 分块解压长度不符: 期望 {expected}, 实得 {produced}"
                )
        return bytes(self.out)


def _decode_palette(data: bytes, pos: int) -> tuple[bytes, int]:
    """读取 256 项 RGBA 调色板（每项 4 字节）。"""
    palette = data[pos:pos + 0x400]
    if len(palette) < 0x400:
        raise CzError("CZ 调色板被截断")
    return palette, pos + 0x400


def _expand_palette(indices: bytes, palette: bytes) -> bytes:
    out = bytearray(len(indices) * 4)
    for i, idx in enumerate(indices):
        out[i * 4:i * 4 + 4] = palette[idx * 4:idx * 4 + 4]
    return bytes(out)


def _delta_filter(buf: bytearray, width: int, height: int,
                  stride: int, third: int, start: int = 0) -> None:
    """逐行 delta（每 3 行中第 1 行不滤波）。"""
    for y in range(height):
        if y % third == 0:
            continue
        dst = start + y * stride
        row_end = dst + stride
        for x in range(dst, row_end):
            buf[x] = (buf[x] + buf[x - stride]) & 0xFF


def decode_cz(data: bytes) -> CzImage:
    """把 CZ0-CZ4 图片解码为 RGBA。

    参数
    ----
    data:
        完整的 CZ 图片字节（不是 PAK 归档）。

    返回
    ----
    CzImage: 宽、高、RGBA 像素、版本号。

    异常
    ----
    CzError: 格式错误、不支持的位深、解压长度不符。
    """
    if not is_cz(data):
        raise CzError("不是 CZ 图片")

    version = data[2] - ord("0")
    header_len = struct.unpack_from("<I", data, 4)[0]
    width, height, bpp = struct.unpack_from("<HHH", data, 8)
    if header_len < 0x10 or header_len > len(data):
        raise CzError(f"CZ 头部长度非法: {header_len}")
    if width == 0 or height == 0 or width > 8192 or height > 8192:
        raise CzError(f"CZ 尺寸非法: {width}x{height}")
    if bpp not in (8, 32):
        raise CzError(f"CZ 位深不支持: {bpp}")

    pos = header_len
    palette = None
    if bpp == 8:
        palette, pos = _decode_palette(data, pos)

    pixel_count = width * height
    expected_raw = pixel_count * (bpp // 8)
    if version == 0:
        raw = data[pos:pos + expected_raw]
        if len(raw) != expected_raw:
            raise CzError("CZ0 像素数据被截断")
    else:
        if pos + 4 > len(data):
            raise CzError("CZ 分块表被截断")
        part_count = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        parts: list[tuple[int, int]] = []
        for _ in range(part_count):
            if pos + 8 > len(data):
                raise CzError("CZ 分块表被截断")
            words, unpacked = struct.unpack_from("<II", data, pos)
            pos += 8
            parts.append((words, unpacked))
        raw = _Lzss().decompress(data, pos, parts)
        if len(raw) != expected_raw:
            raise CzError(
                f"CZ 解压总量不符: 期望 {expected_raw}, 实得 {len(raw)}"
            )

    if bpp == 8:
        if palette is None:
            raise CzError("8bit CZ 缺少调色板")
        return CzImage(width, height, _expand_palette(raw, palette), version)

    if version == 4:
        buf = bytearray(raw)
        third = (height + 2) // 3
        rgb_stride = width * 3
        _delta_filter(buf, width, height, rgb_stride, third)
        alpha_start = pixel_count * 3
        _delta_filter(buf, width, height, width, third, alpha_start)
        # CZ4 的 RGB 平面本身就是 RGB 顺序（不是 BGR）——
        # 实测 Harmonia EVENTCG：若按 BGR 交换，人物肤色会变成蓝色。
        # GARbro ImageCZ.cs 里 UnpackCz4 的 pDst=[+2,+1,+0] 是针对它
        # 自己 CZ1 解出的字节布局；本项目 LZSS 输出与之一致时，
        # 正确映射是直接取用（真实样本逐图验证）。
        rgba = bytearray(pixel_count * 4)
        for i in range(pixel_count):
            p_rgb = i * 3
            p_dst = i * 4
            rgba[p_dst] = buf[p_rgb]
            rgba[p_dst + 1] = buf[p_rgb + 1]
            rgba[p_dst + 2] = buf[p_rgb + 2]
            rgba[p_dst + 3] = buf[alpha_start + i]
        return CzImage(width, height, bytes(rgba), version)

    if version in (2, 3):
        buf = bytearray(raw)
        third = (height + 2) // 3
        stride = width * (4 if version == 2 else 1)
        _delta_filter(buf, width, height, stride, third)

    # CZ0/CZ1/CZ2/CZ3 输出的是 BGRA，转成 RGBA
    rgba = bytearray(raw)
    for i in range(0, len(rgba), 4):
        rgba[i], rgba[i + 2] = rgba[i + 2], rgba[i]
    return CzImage(width, height, bytes(rgba), version)


def to_png(image: CzImage) -> bytes:
    """把解码结果编码为 PNG（仅用标准库，无 Pillow 依赖）。"""
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    raw = bytearray()
    stride = image.width * 4
    for y in range(image.height):
        raw.append(0)  # PNG filter type 0
        raw += image.rgba[y * stride:(y + 1) * stride]
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(
            ">IIBBBBB", image.width, image.height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )
