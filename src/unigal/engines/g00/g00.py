"""RealLive / Siglus G00 位图解码。

参考 rldev vaconv ``g00.ml`` + ``g00-bt.cpp``（GPL）的格式说明与算法。

G00 没有 magic，靠头部一致性校验：
    type(u8) 0=24bit RGB / 1=paletted / 2=多区域RGBA
    width(u16) height(u16)
    type 0/1: compressed_size(u32) uncompressed_size(u32) 数据从 0x0d 开始
    type 2: region_count(u32) + regions[24B] + compressed/uncompressed size

LZSS（decompress_1）：
    flag 字节低位优先，1=字面量，0=backref
    backref = u16；offset = u16 >> 4（12 位），length = (u16 & 0xF) + 2
    从 buf-offset 逐字节复制（允许重叠）

type 0 的 backref 以 3 字节像素为单位：offset = (u16 >> 4) * 3，
length = ((u16 & 0xF) + 1) * 3。

type 3 是 Siglus 的 JPEG-xor 变体：5 字节头后为 JPEG 流，
    对 payload 循环 XOR 256 字节固定表（G00_XOR_T）。
    表与算法参考 siglus-ssu（MIT）。
"""

from __future__ import annotations

import struct

try:
    import numpy as _np
except ImportError:  # numpy 是可选加速依赖
    _np = None

try:
    from numba import njit as _njit
except ImportError:  # numba 是可选加速依赖
    _njit = None

_LZSS_JIT = None


def _get_lzss_jit():
    """惰性编译 LZSS 内核：只在大批量场景才付 JIT 编译成本。"""
    global _LZSS_JIT
    if _LZSS_JIT is None and _njit is not None and _np is not None:
        @_njit(cache=True)
        def _lzss(src, expected):
            out = _np.empty(expected, dtype=_np.uint8)
            pos = 1
            bit = 1
            flag = src[0] if len(src) > 0 else 0
            olen = 0
            while pos < len(src) and olen < expected:
                if bit == 256:
                    if pos >= len(src):
                        break
                    flag = src[pos]
                    pos += 1
                    bit = 1
                if flag & bit:
                    if pos >= len(src):
                        break
                    out[olen] = src[pos]
                    olen += 1
                    pos += 1
                else:
                    if pos + 2 > len(src):
                        break
                    count = src[pos] | (src[pos + 1] << 8)
                    pos += 2
                    off = count >> 4
                    ln = (count & 0xF) + 2
                    if off == 0 or off > olen:
                        return out[:0]  # 错误标记：空数组
                    for _ in range(ln):
                        if olen >= expected:
                            break
                        out[olen] = out[olen - off]
                        olen += 1
                bit <<= 1
            return out[:olen]

        _LZSS_JIT = _lzss
    return _LZSS_JIT

SUPPORTED_TYPES = (0, 1, 2, 3)

# Siglus G00 type3 的 256 字节 XOR 表（来自 siglus-ssu const.py）
G00_XOR_T = bytes.fromhex(
    "450c85c07514e55d8b55ecc05b8bc38b"
    "81ff0000040085ff6a0076b043007649"
    "008b7de88b75a1e00c85c0c075783044"
    "0085ff7637811dd0ff000075448bb043"
    "45f88d55fc52007668000004006a438b"
    "b143006a05ff50ffd3a1e0040056152c"
    "440085c07409c3a15f5e338be55de030"
    "040081c6000081ef0400853044000000"
    "5dc38b55f88d5e5b4dfc51c4045f8be5"
    "4300ebd88b45ff15e883c05756522cb1"
    "01008b7de88900e845f48b20506a4728"
    "005053ff1534e46ab143000c8b45006a"
    "8b4dec89088a85c045f0848b45107405"
    "f528010083c4526a08894583c22000e8"
    "e8f4fbffff8b8b5d450c83c074c5f853"
    "c40885c0755630448b1dd0f0a1e00083"
)


class G00Error(ValueError):
    """G00 格式错误。"""


def _decompress(src: bytes, expected: int, *, pixel: bool = False) -> bytes:
    """G00 LZSS 解压。pixel=True 时按 3 字节像素处理（type 0）。"""
    if not pixel and _np is not None and _njit is not None and expected > 65536:
        # 大块用 numba JIT（约 10 倍快）；首次编译成本对批量场景可摊薄
        jit = _get_lzss_jit()
        if jit is not None:
            arr = _np.frombuffer(src, dtype=_np.uint8)
            decoded = jit(arr, expected)
            if len(decoded) == expected:
                return decoded.tobytes()
    out = bytearray()
    pos = 1
    bit = 1
    flag = src[0] if src else 0
    while pos < len(src) and len(out) < expected:
        if bit == 256:
            if pos >= len(src):
                break
            flag = src[pos]
            pos += 1
            bit = 1
        if flag & bit:
            need = 3 if pixel else 1
            if pos + need > len(src):
                break
            if pixel:
                out += src[pos:pos + 3]
                pos += 3
            else:
                out.append(src[pos])
                pos += 1
        else:
            if pos + 2 > len(src):
                break
            count = src[pos] | (src[pos + 1] << 8)
            pos += 2
            if pixel:
                off = (count >> 4) * 3
                ln = ((count & 0xF) + 1) * 3
            else:
                off = count >> 4
                ln = (count & 0xF) + 2
            if off == 0 or off > len(out):
                raise G00Error(f"LZSS 回溯偏移越界: {off} > {len(out)}")
            for _ in range(ln):
                if len(out) >= expected:
                    break
                out.append(out[-off])
        bit <<= 1
    if len(out) < expected:
        raise G00Error(f"解压不完整: {len(out)} < {expected}")
    return bytes(out)


def _to_png(rgba: bytes, width: int, height: int) -> bytes:
    """把 RGBA 原始像素编码为 PNG（仅用标准库）。"""
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw += rgba[y * stride:(y + 1) * stride]
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw)))
        + chunk(b"IEND", b"")
    )


def is_g00(data: bytes, file_size: int | None = None) -> bool:
    """按头部一致性判断是否为支持的 G00 文件。

    ``data`` 只需前 64 字节；``file_size`` 为完整文件大小，用于校验
    compressed_size 字段。不传时用 len(data)（适合已读入完整数据的场景）。
    """
    total = file_size if file_size is not None else len(data)
    if len(data) < 13 or total < 13:
        return False
    t = data[0]
    if t not in SUPPORTED_TYPES:
        return False
    w, h = struct.unpack_from("<HH", data, 1)
    # 宽度仍限 8192（横向超宽图现实中不存在，越界基本意味着头部错位）；
    # 高度不设硬上限：SPRB 的片尾滚动图是合法的 1920x28000 超长条，
    # 旧的 h > 8192 会把它误判为非 G00。改用总像素上限控制内存
    # （type2 解码要分配 w*h*4 字节画布，100M 像素 ≈ 400MB 封顶）。
    if w == 0 or h == 0 or w > 8192 or w * h > 100_000_000:
        return False
    if t in (0, 1):
        cs, us = struct.unpack_from("<II", data, 5)
        return cs == total - 5
    if t == 3:
        # XOR 前两字节即可得到 JPEG SOI（0xff 0xd8）
        if len(data) < 7:
            return False
        return (data[5] ^ G00_XOR_T[0]) == 0xFF and (data[6] ^ G00_XOR_T[1]) == 0xD8
    # type 2: region 表可能在 64 字节之外，需要更多头部数据
    n = struct.unpack_from("<I", data, 5)[0]
    if n == 0 or n > 4096:
        return False
    ho = 9 + n * 24
    if ho + 8 > total:
        return False
    if len(data) < ho + 8:
        return False
    cs, us = struct.unpack_from("<II", data, ho)
    return cs == total - ho


def _xor_type3(payload: bytes) -> bytes:
    """对 type3 payload 循环 XOR 256 字节表。

    有 numpy 时用向量化（约 60 倍快），无 numpy 时回退纯 Python 循环。
    两条路径逐字节完全一致。
    """
    if _np is not None:
        arr = _np.frombuffer(payload, dtype=_np.uint8)
        tbl = _np.frombuffer(bytes(G00_XOR_T), dtype=_np.uint8)
        return (_np.bitwise_xor(arr, _np.resize(tbl, arr.size))).tobytes()
    out = bytearray(payload)
    for i in range(len(out)):
        out[i] ^= G00_XOR_T[i & 0xFF]
    return bytes(out)


def decode_g00(data: bytes) -> bytes:
    """解码 G00 文件，返回 PNG 字节。"""
    if len(data) < 13:
        raise G00Error("G00 文件太短")
    t = data[0]
    if t not in SUPPORTED_TYPES:
        raise G00Error(f"不支持的 G00 类型: {t}")
    width, height = struct.unpack_from("<HH", data, 1)

    if t == 3:
        # payload（跳过 5 字节头）是循环 XOR 混淆的 JPEG
        out = _xor_type3(data[5:])
        if not out.startswith(b"\xff\xd8"):
            raise G00Error("G00 type3 XOR 后不是 JPEG")
        return out  # 返回 JPEG 字节（适配器按 .jpeg 落盘）

    if t == 0:
        cs, _us = struct.unpack_from("<II", data, 5)
        if cs != len(data) - 5:
            raise G00Error("G00 type0 压缩长度不匹配")
        rgb = _decompress(data[13:13 + cs - 8], width * height * 3, pixel=True)
        rgba = bytearray(width * height * 4)
        for i in range(width * height):
            rgba[i * 4:i * 4 + 3] = rgb[i * 3:i * 3 + 3]
            rgba[i * 4 + 3] = 0xFF
        return _to_png(bytes(rgba), width, height)

    if t == 1:
        cs, us = struct.unpack_from("<II", data, 5)
        if cs != len(data) - 5:
            raise G00Error("G00 type1 压缩长度不匹配")
        out = _decompress(data[13:13 + cs - 8], us)
        if len(out) < 2:
            raise G00Error("G00 type1 调色板缺失")
        pal_len = struct.unpack_from("<H", out, 0)[0]
        pal = out[2:2 + pal_len * 4]
        idx = out[2 + pal_len * 4:2 + pal_len * 4 + width * height]
        if len(idx) < width * height:
            raise G00Error("G00 type1 索引数据不足")
        rgba = bytearray(width * height * 4)
        for i, v in enumerate(idx[:width * height]):
            p = v * 4
            if p + 3 >= len(pal):
                raise G00Error(f"G00 type1 调色板索引越界: {v}")
            rgba[i * 4:i * 4 + 4] = pal[p:p + 4]
        return _to_png(bytes(rgba), width, height)

    # type 2
    n = struct.unpack_from("<I", data, 5)[0]
    regions = [
        struct.unpack_from("<6i", data, 9 + i * 24)
        for i in range(n)
    ]
    ho = 9 + n * 24
    cs, us = struct.unpack_from("<II", data, ho)
    if cs != len(data) - ho:
        raise G00Error("G00 type2 压缩长度不匹配")
    out = _decompress(data[ho + 8:ho + cs], us)
    if len(out) < 4:
        raise G00Error("G00 type2 block index 缺失")
    block_count = struct.unpack_from("<I", out, 0)[0]
    if block_count != n:
        raise G00Error(f"G00 type2 block 数不匹配: {block_count} != {n}")

    canvas = bytearray(width * height * 4)
    for i, (x1, y1, _x2, _y2, _ox, _oy) in enumerate(regions):
        off, ln = struct.unpack_from("<ii", out, 4 + i * 8)
        if ln <= 0:
            continue
        if off < 0 or off + ln > len(out):
            raise G00Error(f"G00 type2 block 越界: off={off} len={ln}")
        block = out[off:off + ln]
        if len(block) < 4 or struct.unpack_from("<H", block, 0)[0] != 1:
            raise G00Error("G00 type2 block 类型未知")
        parts = struct.unpack_from("<H", block, 2)[0]
        p = 0x74
        for _ in range(parts):
            if p + 0x5C > len(block):
                raise G00Error("G00 type2 part 表越界")
            px, py, _tr, pw, ph = struct.unpack_from("<hhhhh", block, p)
            p += 0x5C
            x = px + x1
            y = py + y1
            for ly in range(ph):
                dst = (x + (y + ly) * width) * 4
                line = block[p:p + pw * 4]
                if len(line) < pw * 4:
                    raise G00Error("G00 type2 part 像素数据不足")
                p += pw * 4
                if 0 <= x < width and 0 <= y + ly < height:
                    canvas[dst:dst + len(line)] = line
    return _to_png(bytes(canvas), width, height)
