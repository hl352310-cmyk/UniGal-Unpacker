"""Kirikiri TLG 图像解码器。

支持 TLG5 / TLG6 / TLG0（SDS 封装）格式解码为 RGBA 字节流。

格式说明：
- TLG5：快速无损压缩（LZSS 滑动窗口 + 差分颜色）
- TLG6：高压缩率（Golomb-Rice 熵编码 + 预测滤波器）
- TLG0：SDS 封装，内含 TLG5/TLG6

参考：
- krkrz/krkrz visual/LoadTLG.cpp（官方实现）
- vn-tools/arc_unpacker dec/kirikiri/tlg/（C++ 实现）
- Forlos/tlg.py（Python 移植）
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

# magic 常量
TLG0_MAGIC = b"TLG0.0\x00sds\x1a"
TLG5_MAGIC = b"TLG5.0\x00raw\x1a"
TLG6_MAGIC = b"TLG6.0\x00raw\x1a"

# TLG6 常量
TVP_TLG6_GOLOMB_N_COUNT = 4
W_BLOCK_SIZE = 8
H_BLOCK_SIZE = 8
LEADING_ZERO_TABLE_BITS = 12
LEADING_ZERO_TABLE_SIZE = 1 << LEADING_ZERO_TABLE_BITS


@dataclass
class TlgImage:
    """解码后的 TLG 图像。"""

    width: int
    height: int
    #: RGBA 字节流（每像素 4 字节，行优先）
    pixels: bytes


class TlgDecodeError(Exception):
    """TLG 解码错误。"""


# ============================================================================
# LZSS 滑动窗口解压（TLG5 与 TLG6 filter_types 共用）
# ============================================================================

class LzssDecompressor:
    """LZSS 解压器，滑动窗口 4096 字节。

    滑动窗口（dictionary）和写指针（offset）跨多次解压调用保持，
    这是 TLG5 跨 block 正确解压的关键（对应 krkrz 的 ``r`` 参数）。
    """

    def __init__(self):
        self.dictionary = bytearray(4096)
        self.offset = 0

    def decompress(self, input_buf: bytes, output_size: int) -> bytearray:
        output = bytearray(output_size)
        output_index = 0
        i = 0
        input_size = len(input_buf)
        flags = 0

        while i < input_size:
            flags >>= 1
            if (flags & 0x100) != 0x100:
                if i >= input_size:
                    break
                flags = input_buf[i] | 0xFF00
                i += 1

            if flags & 1:
                # 引用：从滑动窗口复制
                if i + 1 >= input_size:
                    break
                x0 = input_buf[i]
                x1 = input_buf[i + 1]
                i += 2
                position = x0 | ((x1 & 0x0F) << 8)
                length = 3 + ((x1 & 0xF0) >> 4)
                if length == 18:
                    if i >= input_size:
                        break
                    length += input_buf[i]
                    i += 1
                for _ in range(length):
                    if output_index >= output_size:
                        break
                    c = self.dictionary[position]
                    output[output_index] = c
                    output_index += 1
                    self.dictionary[self.offset] = c
                    self.offset = (self.offset + 1) & 0xFFF
                    position = (position + 1) & 0xFFF
            else:
                # 字面量
                if i >= input_size:
                    break
                c = input_buf[i]
                i += 1
                if output_index >= output_size:
                    break
                output[output_index] = c
                output_index += 1
                self.dictionary[self.offset] = c
                self.offset = (self.offset + 1) & 0xFFF

        return output


# ============================================================================
# TLG5 解码
# ============================================================================

def _decode_tlg5(data: bytes) -> TlgImage:
    pos = len(TLG5_MAGIC)
    if pos + 13 > len(data):
        raise TlgDecodeError("TLG5 头部不完整")

    colors = data[pos]
    pos += 1
    width, height, block_height = struct.unpack_from("<III", data, pos)
    pos += 12

    if colors not in (3, 4):
        raise TlgDecodeError(f"不支持的 colors: {colors}")

    block_count = (height - 1) // block_height + 1

    # 跳过 block size 区段（block_count 个 u32）
    pos += block_count * 4

    # 输出 RGBA 缓冲（平面展开，先按 [c][y][x] 存再合成为 RGBA）
    planes = [bytearray(width * height) for _ in range(colors)]
    decompressor = LzssDecompressor()

    for y_blk in range(0, height, block_height):
        y_lim = min(y_blk + block_height, height)

        # 解压每个 channel 到 outbuf
        for c in range(colors):
            mark = data[pos]
            pos += 1
            size = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            chunk = data[pos:pos + size]
            pos += size

            if mark == 0:
                buf = decompressor.decompress(chunk, width * block_height)
            else:
                buf = bytearray(chunk)
            planes[c][y_blk * width:y_blk * width + len(buf)] = buf

    # 颜色合成（参考 arc_unpacker load_pixel_block_row）
    pixels = bytearray(width * height * 4)
    for y in range(height):
        # 每行重置横向累加器
        prev = [0, 0, 0, 0]
        for x in range(width):
            b = planes[0][y * width + x]
            g = planes[1][y * width + x]
            r = planes[2][y * width + x]
            a = planes[3][y * width + x] if colors == 4 else 0xFF

            b += g
            r += g

            # 通道顺序：planes 是 [B, G, R, A]，输出 RGBA 需 [R, G, B, A]
            vals = [r, g, b, a]
            for c in range(colors):
                prev[c] += vals[c]
                v = prev[c]
                if y > 0:
                    v += pixels[(y - 1) * width * 4 + x * 4 + c]
                idx = y * width * 4 + x * 4
                pixels[idx + c] = v & 0xFF
            if colors == 3:
                pixels[y * width * 4 + x * 4 + 3] = 0xFF

    return TlgImage(width, height, bytes(pixels))


# ============================================================================
# TLG6 解码
# ============================================================================

def _build_leading_zero_table():
    table = [0] * LEADING_ZERO_TABLE_SIZE
    for i in range(LEADING_ZERO_TABLE_SIZE):
        count = 0
        j = 1
        while j != LEADING_ZERO_TABLE_SIZE and not (i & j):
            j <<= 1
            count += 1
        count += 1
        if j == LEADING_ZERO_TABLE_SIZE:
            count = 0
        table[i] = count
    return table


LEADING_ZERO_TABLE = _build_leading_zero_table()


def _build_golomb_bit_length_table():
    golomb_compression_table = [
        [3, 7, 15, 27, 63, 108, 223, 448, 130],
        [3, 5, 13, 24, 51, 95, 192, 384, 257],
        [2, 5, 12, 21, 39, 86, 155, 320, 384],
        [2, 3, 9, 18, 33, 61, 129, 258, 511],
    ]
    table = [[0] * TVP_TLG6_GOLOMB_N_COUNT for _ in range(TVP_TLG6_GOLOMB_N_COUNT * 2 * 128)]
    for n in range(TVP_TLG6_GOLOMB_N_COUNT):
        a = 0
        for i in range(9):
            for _ in range(golomb_compression_table[n][i]):
                table[a][n] = i
                a += 1
    return table


GOLOMB_BIT_LENGTH_TABLE = _build_golomb_bit_length_table()


def _decode_golomb(pixel_buf, start_index, pixel_count, bit_pool):
    """Golomb 解码。"""
    bit_pool_index = 0
    pixel_buf_index = start_index
    n = TVP_TLG6_GOLOMB_N_COUNT - 1
    a = 0
    bit_pos = 1
    zero = (bit_pool[0] & 1) == 0

    while pixel_buf_index < pixel_count * 4:
        # 前导零
        t = int.from_bytes(bit_pool[bit_pool_index:bit_pool_index + 4], "little") >> bit_pos
        b = LEADING_ZERO_TABLE[t & (LEADING_ZERO_TABLE_SIZE - 1)]
        bit_count = b
        while not b:
            bit_count += LEADING_ZERO_TABLE_BITS
            bit_pos += LEADING_ZERO_TABLE_BITS
            bit_pool_index += bit_pos >> 3
            bit_pos &= 7
            t = int.from_bytes(bit_pool[bit_pool_index:bit_pool_index + 4], "little") >> bit_pos
            b = LEADING_ZERO_TABLE[t & (LEADING_ZERO_TABLE_SIZE - 1)]
            bit_count += b
        bit_pos += b
        bit_pool_index += bit_pos >> 3
        bit_pos &= 7

        bit_count -= 1
        count = 1 << bit_count
        t = int.from_bytes(bit_pool[bit_pool_index:bit_pool_index + 4], "little")
        count += (t >> bit_pos) & (count - 1)
        bit_pos += bit_count
        bit_pool_index += bit_pos >> 3
        bit_pos &= 7

        if zero:
            while True:
                pixel_buf[pixel_buf_index] = 0
                pixel_buf_index += 4
                count -= 1
                if count <= 0:
                    break
        else:
            while True:
                bit_count = 0
                t = int.from_bytes(bit_pool[bit_pool_index:bit_pool_index + 4], "little") >> bit_pos
                if t:
                    b = LEADING_ZERO_TABLE[t & (LEADING_ZERO_TABLE_SIZE - 1)]
                    bit_count = b
                    while not b:
                        bit_count += LEADING_ZERO_TABLE_BITS
                        bit_pos += LEADING_ZERO_TABLE_BITS
                        bit_pool_index += bit_pos >> 3
                        bit_pos &= 7
                        t = int.from_bytes(bit_pool[bit_pool_index:bit_pool_index + 4], "little") >> bit_pos
                        b = LEADING_ZERO_TABLE[t & (LEADING_ZERO_TABLE_SIZE - 1)]
                        bit_count += b
                    bit_count -= 1
                else:
                    bit_pool_index += 5
                    bit_count = bit_pool[bit_pool_index - 1]
                    bit_pos = 0

                t = int.from_bytes(bit_pool[bit_pool_index:bit_pool_index + 4], "little")
                k = GOLOMB_BIT_LENGTH_TABLE[a][n]
                v = (bit_count << k) + ((t >> 0) & ((1 << k) - 1))
                sign = (v & 1) - 1
                v >>= 1
                a += v
                pixel_buf[pixel_buf_index] = ((v ^ sign) + sign + 1) & 0xFF
                pixel_buf_index += 4
                bit_pos += k
                bit_pool_index += bit_pos >> 3
                bit_pos &= 7
                n -= 1
                if n < 0:
                    a >>= 1
                    n = TVP_TLG6_GOLOMB_N_COUNT - 1
                count -= 1
                if count <= 0:
                    break
        zero = not zero


def _transformer(idx: int):
    t = (
        lambda r, g, b: (r, g, b),
        lambda r, g, b: ((r + g) & 0xFF, g, (b + g) & 0xFF),
        lambda r, g, b: ((r + g + b) & 0xFF, (g + b) & 0xFF, b),
        lambda r, g, b: (r, (g + r) & 0xFF, (b + r + g) & 0xFF),
        lambda r, g, b: ((r + r + g + b) & 0xFF, (g + b + r) & 0xFF, (b + r) & 0xFF),
        lambda r, g, b: (r, (g + b + r) & 0xFF, (b + r) & 0xFF),
        lambda r, g, b: (r, g, (b + g) & 0xFF),
        lambda r, g, b: (r, (g + b) & 0xFF, b),
        lambda r, g, b: ((r + g) & 0xFF, g, b),
        lambda r, g, b: ((r + b) & 0xFF, (g + r + b) & 0xFF, (b + r + b + g) & 0xFF),
        lambda r, g, b: (r, (g + r) & 0xFF, (b + r) & 0xFF),
        lambda r, g, b: ((r + b) & 0xFF, (g + b) & 0xFF, b),
        lambda r, g, b: ((r + b) & 0xFF, (g + r + b) & 0xFF, b),
        lambda r, g, b: ((r + b + g) & 0xFF, (g + r + b + g) & 0xFF, (b + g) & 0xFF),
        lambda r, g, b: ((r + b + g + r) & 0xFF, (g + r) & 0xFF, (b + g + r) & 0xFF),
        lambda r, g, b: ((r + (b << 1)) & 0xFF, (g + (b << 1)) & 0xFF, b),
    )
    return t[idx & 15]


def _gt_mask(a: int, b: int) -> int:
    x = (~b) & 0xFFFFFFFF
    y = ((a & x) + (((a ^ x) >> 1) & 0x7F7F7F7F)) & 0x80808080
    return ((y >> 7) + 0x7F7F7F7F) ^ 0x7F7F7F7F


def _packed_bytes_add(a: int, b: int) -> int:
    return a + b - ((((a & b) << 1) + ((a ^ b) & 0xFEFEFEFE)) & 0x01010100)


def _decode_line(
    prev_line, cur_line, width, start_block, block_limit,
    filter_types, skip_block_bytes, input_buf, initialp, odd_skip,
    direction, channel_count,
):
    """解码一行像素（参考 TVPTLG6DecodeLine）。"""
    p = 0
    up = 0
    prev_line_index = 0
    cur_line_index = 0
    input_buf_index = 0

    if start_block:
        prev_line_index += start_block * W_BLOCK_SIZE
        cur_line_index += start_block * W_BLOCK_SIZE
        up = prev_line[prev_line_index - 1]
        p = cur_line[cur_line_index - 1]
    else:
        p = up = initialp

    input_buf_index += (skip_block_bytes * start_block) * 4
    step = 1 if (direction & 1) else -1

    for i in range(start_block, block_limit):
        w = width - i * W_BLOCK_SIZE
        if w > W_BLOCK_SIZE:
            w = W_BLOCK_SIZE
        ww = w
        if step == -1:
            input_buf_index += (ww - 1) * 4
        if i & 1:
            input_buf_index += (odd_skip * ww) * 4

        use_avg = (filter_types[i] & 1) == 0
        transformer = _transformer(filter_types[i] >> 1)

        while True:
            a = input_buf[input_buf_index + 3]
            r = input_buf[input_buf_index + 2]
            g = input_buf[input_buf_index + 1]
            b = input_buf[input_buf_index]
            r, g, b = transformer(r, g, b)

            u = prev_line[prev_line_index]
            v = (0xFF0000 & (b << 16)) + (0xFF00 & (g << 8)) + (0xFF & r) + (a << 24)

            if use_avg:
                p = _packed_bytes_add(
                    (p & u) + (((p ^ u) & 0xFEFEFEFE) >> 1) + ((p ^ u) & 0x01010101),
                    v,
                ) & 0xFFFFFFFF
            else:
                mask = _gt_mask(p, u)
                ab = (p ^ u) & mask
                aa = ab ^ p
                bb = ab ^ u
                a_mask = _gt_mask(aa, up)
                b_mask = _gt_mask(up, bb)
                m = ~(a_mask | b_mask)
                p = _packed_bytes_add(
                    (b_mask & aa) | (a_mask & bb) | ((bb & m) - (up & m) + (aa & m)),
                    v,
                ) & 0xFFFFFFFF

            if channel_count == 3:
                p |= 0xFF000000

            up = u
            cur_line[cur_line_index] = p & 0xFF
            cur_line[cur_line_index + 1] = (p >> 8) & 0xFF
            cur_line[cur_line_index + 2] = (p >> 16) & 0xFF
            cur_line[cur_line_index + 3] = (p >> 24) & 0xFF
            cur_line_index += 4
            prev_line_index += 4
            input_buf_index += step * 4
            w -= 1
            if w <= 0:
                break

        input_buf_index += (skip_block_bytes + (-ww if step == 1 else 1)) * 4
        if i & 1:
            input_buf_index -= (odd_skip * ww) * 4


def _decode_tlg6(data: bytes) -> TlgImage:
    pos = len(TLG6_MAGIC)
    if pos + 4 > len(data):
        raise TlgDecodeError("TLG6 头部不完整")

    colors = data[pos]
    pos += 1
    data_flag = data[pos]
    pos += 1
    color_type = data[pos]
    pos += 1
    external_golomb = data[pos]
    pos += 1
    width, height, max_bit_length = struct.unpack_from("<III", data, pos)
    pos += 12

    if external_golomb:
        raise TlgDecodeError("不支持 external Golomb 位长表")

    x_block_count = (width - 1) // W_BLOCK_SIZE + 1
    y_block_count = (height - 1) // H_BLOCK_SIZE + 1
    main_count = width // W_BLOCK_SIZE
    fraction = width - main_count * W_BLOCK_SIZE

    # filter_types（LZSS 压缩）
    ft_size = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    ft_compressed = data[pos:pos + ft_size]
    pos += ft_size

    ft_output = bytearray(x_block_count * y_block_count)
    ft_state = LzssDecompressor()
    # 初始化字典（参考 krkrz：0..31 和 0..15 交错）
    idx = 0
    for i in range(32):
        for j in range(16):
            for _ in range(4):
                ft_state.dictionary[idx] = i
                idx += 1
            for _ in range(4):
                ft_state.dictionary[idx] = j
                idx += 1
    ft_state.offset = 0
    filter_types = ft_state.decompress(ft_compressed, x_block_count * y_block_count)

    # 解码每个 line
    pixels = bytearray(width * height * 4)
    prev_line = bytearray(width * 4)

    for y in range(0, height, H_BLOCK_SIZE):
        y_lim = min(y + H_BLOCK_SIZE, height)
        pixel_count = (y_lim - y) * width

        pixel_buf = bytearray(4 * 4 * width * H_BLOCK_SIZE)
        for c in range(colors):
            length = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            method = (length >> 30) & 3
            length &= 0x3FFFFFFF
            bit_pool_size = (length + H_BLOCK_SIZE - 1) // H_BLOCK_SIZE
            bit_pool = data[pos:pos + bit_pool_size]
            pos += bit_pool_size

            if method != 0:
                raise TlgDecodeError(f"不支持的压缩 method: {method}（仅 Golomb 支持）")

            _decode_golomb(pixel_buf, c, pixel_count, bit_pool)

        ft = filter_types[(y // H_BLOCK_SIZE) * x_block_count:]
        skip_bytes = (y_lim - y) * W_BLOCK_SIZE

        for yy in range(y, y_lim):
            cur_line = bytearray(width * 4)
            direction = (yy & 1) ^ 1
            odd_skip = (y_lim - yy - 1) - (yy - y)

            if main_count:
                start = (width if width < W_BLOCK_SIZE else W_BLOCK_SIZE) * (yy - y)
                _decode_line(
                    prev_line, cur_line, width, 0, main_count,
                    ft, skip_bytes, pixel_buf[start * 4:],
                    0xFF000000 if colors == 3 else 0, odd_skip, direction, colors,
                )
            if main_count != x_block_count:
                ww = fraction
                if ww > W_BLOCK_SIZE:
                    ww = W_BLOCK_SIZE
                start = ww * (yy - y)
                _decode_line(
                    prev_line, cur_line, width, main_count, x_block_count,
                    ft, skip_bytes, pixel_buf[start * 4:],
                    0xFF000000 if colors == 3 else 0, odd_skip, direction, colors,
                )

            pixels[yy * width * 4:(yy + 1) * width * 4] = cur_line
            prev_line = cur_line

    return TlgImage(width, height, bytes(pixels))


# ============================================================================
# 入口
# ============================================================================

def probe_size(data: bytes) -> tuple[int, int] | None:
    """只读头部拿到 ``(宽, 高)``，不解码像素。

    分层解析需要先知道每块图的尺寸来判断哪些层铺满画布，
    但为了这一步去解码整张 1080p 太浪费——真实样本里 81 张图要几十秒。
    """
    if data.startswith(TLG0_MAGIC):
        try:
            return probe_size(_unwrap_sds(data))
        except (TlgDecodeError, ValueError):
            return None
    if data.startswith(TLG5_MAGIC):
        pos = len(TLG5_MAGIC) + 1
        if pos + 12 > len(data):
            return None
        width, height = struct.unpack_from("<II", data, pos)
        return (width, height)
    if data.startswith(TLG6_MAGIC):
        pos = len(TLG6_MAGIC) + 4
        if pos + 12 > len(data):
            return None
        width, height = struct.unpack_from("<II", data, pos)
        return (width, height)
    return None


def decode_tlg(data: bytes) -> TlgImage:
    """解码 TLG 数据为 RGBA 图像。

    自动识别 TLG5 / TLG6 / TLG0（SDS 封装）。
    """
    if len(data) < 11:
        raise TlgDecodeError("TLG 数据太短")

    magic = data[:11]
    if magic == TLG5_MAGIC:
        return _decode_tlg5(data)
    if magic == TLG6_MAGIC:
        return _decode_tlg6(data)
    if magic == TLG0_MAGIC:
        return decode_tlg(_unwrap_sds(data))
    raise TlgDecodeError(f"不支持的 TLG magic: {magic!r}")


def _unwrap_sds(data: bytes) -> bytes:
    """解 SDS 封装，返回内层 TLG 数据。

    SDS 头格式（TLG0）：
        "TLG0.0\\x00sds\\x1a" (11 字节)
        + 数据长度 (u32 LE)
        + 内层 TLG 数据（TLG5/TLG6）
    内层数据从 offset 0x0f（15）开始。
    """
    if len(data) < 15:
        raise TlgDecodeError("SDS 头不完整")
    inner = data[15:]
    if inner[:6] in (b"TLG5.0", b"TLG6.0"):
        return inner
    # 回退：扫描内层 magic
    for offset in range(11, min(len(data), 0x40)):
        if data[offset:offset + 6] in (b"TLG5.0", b"TLG6.0"):
            return data[offset:]
    raise TlgDecodeError("SDS 内层不是 TLG5/TLG6")


def decode_tlg_file(path: str) -> TlgImage:
    """从文件解码 TLG。"""
    with open(path, "rb") as f:
        return decode_tlg(f.read())


# ============================================================================
# PNG 编码（不依赖 Pillow，用标准库手写 PNG）
# ============================================================================

def to_png_bytes(image: TlgImage) -> bytes:
    """将 TlgImage 编码为 PNG 字节流（RGBA 8-bit）。"""
    width, height = image.width, image.height

    def chunk(tag: bytes, data: bytes) -> bytes:
        out = struct.pack(">I", len(data)) + tag + data
        out += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return out

    # PNG 签名
    signature = b"\x89PNG\r\n\x1a\n"

    # IHDR
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    ihdr_chunk = chunk(b"IHDR", ihdr)

    # IDAT：每行加 filter 字节(0) + RGBA 数据
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)  # filter type 0 (None)
        raw += image.pixels[y * stride:(y + 1) * stride]
    idat_chunk = chunk(b"IDAT", zlib.compress(bytes(raw), 9))

    # IEND
    iend_chunk = chunk(b"IEND", b"")

    return signature + ihdr_chunk + idat_chunk + iend_chunk
