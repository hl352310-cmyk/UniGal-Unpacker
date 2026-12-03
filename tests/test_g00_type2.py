"""G00 type2（多区域 RGBA）合成样本解码测试。

现有 test_g00.py 只覆盖 type0/1/3，type2 解码分支（g00.py 291-334 行）
此前完全无覆盖。这里用自构造的最小 type2 字节流验证：
  - 单区域 / 多区域解码的像素正确性（解 PNG 的 IDAT 校验真实像素）
  - 块目录、块头、part 表的各类错误分支
  - is_g00 对 type2 的判据（含 region_count 边界）

另含 SPRB 真实 staffroll 样本的 is_g00 断言（回归护栏：is_g00 已改用总像素
上限，这些 1920×28000 等超长片尾图应被正确识别）。真实文件不存在时
skip 而非 fail，保证 CI（无游戏文件）安全；CI 侧另由 TestPixelCapGuard
用纯合成头部覆盖同一守卫，二者互补。
"""

from __future__ import annotations

import os
import struct
import zlib

import pytest

from unigal.engines.g00 import g00


# --------------------------------------------------------------------------
# 构造工具
# --------------------------------------------------------------------------
def _lzss_all_literals(data: bytes) -> bytes:
    """把任意字节流编码成「全字面量」LZSS（每 8 字节一组 flag=0xFF..）。"""
    out = bytearray()
    for i in range(0, len(data), 8):
        chunk = data[i:i + 8]
        out.append((1 << len(chunk)) - 1)
        out += chunk
    return bytes(out)


def _make_block(parts_with_pixels) -> bytes:
    """构造一个 type2 块。

    parts_with_pixels: [( (px,py,tr,pw,ph), pixel_bytes ), ...]
    块布局：u16 type=1 + u16 parts + 填充到 0x74 + 每 part 0x5C 头 + 该 part 像素。
    """
    b = bytearray()
    b += struct.pack("<HH", 1, len(parts_with_pixels))
    b += b"\x00" * (0x74 - 4)
    for (px, py, tr, pw, ph), pdata in parts_with_pixels:
        hdr = struct.pack("<hhhhh", px, py, tr, pw, ph)
        b += hdr + b"\x00" * (0x5C - len(hdr))
        b += pdata
    return bytes(b)


def _build_type2(w: int, h: int, regions, blocks, *,
                 header_n=None, out_n=None, cs_override=None) -> bytes:
    """构造完整 type2 文件字节流（region 表 + 块目录 + LZSS 压缩块数据）。

    header_n: 写入头部的 region_count（默认 = len(regions)），用于构造非法计数。
    out_n:    写入解压流内的 block_count（默认 = len(regions)），用于构造不匹配。
    """
    nreg = len(regions)
    header_n = nreg if header_n is None else header_n
    out_n = nreg if out_n is None else out_n

    header_len = 4 + nreg * 8
    cur = header_len
    offs = []
    for blk in blocks:
        offs.append((cur, len(blk)))
        cur += len(blk)
    out = struct.pack("<I", out_n)
    for o, l in offs:
        out += struct.pack("<ii", o, l)
    out += b"".join(blocks)
    us = len(out)
    payload = _lzss_all_literals(out)
    cs = 8 + len(payload) if cs_override is None else cs_override

    head = struct.pack("<BHH", 2, w, h) + struct.pack("<I", header_n)
    for r in regions:
        head += struct.pack("<6i", *r)
    head += struct.pack("<II", cs, us)
    return head + payload


def _build_type2_raw_out(w: int, h: int, regions, out_bytes: bytes, *, us=None) -> bytes:
    """用给定的解压后 out 字节流构造 type2（用于注入非法块目录/短 out）。"""
    n = len(regions)
    us = len(out_bytes) if us is None else us
    payload = _lzss_all_literals(out_bytes)
    cs = 8 + len(payload)
    head = struct.pack("<BHH", 2, w, h) + struct.pack("<I", n)
    for r in regions:
        head += struct.pack("<6i", *r)
    head += struct.pack("<II", cs, us)
    return head + payload


def _png_rgba(png: bytes):
    """解出 PNG 的 (width, height, rows[list[bytes]])，每行 RGBA。"""
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    i = 8
    w = h = 0
    idat = bytearray()
    while i < len(png):
        ln = struct.unpack_from(">I", png, i)[0]
        typ = png[i + 4:i + 8]
        body = png[i + 8:i + 8 + ln]
        if typ == b"IHDR":
            w, h = struct.unpack_from(">II", body, 0)
        elif typ == b"IDAT":
            idat += body
        i += 12 + ln
    raw = zlib.decompress(bytes(idat))
    stride = w * 4
    rows = []
    p = 0
    for _ in range(h):
        assert raw[p] == 0  # filter type 0 (None)，_to_png 固定写 0
        rows.append(raw[p + 1:p + 1 + stride])
        p += 1 + stride
    return w, h, rows


RED = bytes([0xFF, 0x00, 0x00, 0xFF])
GREEN = bytes([0x00, 0xFF, 0x00, 0xFF])
BLUE = bytes([0x00, 0x00, 0xFF, 0xFF])


# --------------------------------------------------------------------------
# 正常解码
# --------------------------------------------------------------------------
class TestType2Decode:
    def test_single_region_pixels(self):
        # 2x1，一个区域覆盖整行，一个 part 写 2 像素
        regions = [(0, 0, 1, 0, 0, 0)]
        blk = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        data = _build_type2(2, 1, regions, [blk])
        assert g00.is_g00(data, len(data))
        w, h, rows = _png_rgba(g00.decode_g00(data))
        assert (w, h) == (2, 1)
        assert rows[0] == RED + GREEN

    def test_multi_region_pixels(self):
        # 2x2，两个区域各覆盖一行，各自块写入对应行
        regions = [(0, 0, 1, 0, 0, 0), (0, 1, 1, 1, 0, 0)]
        b0 = _make_block([((0, 0, 0, 2, 1), RED + RED)])
        b1 = _make_block([((0, 0, 0, 2, 1), BLUE + BLUE)])
        data = _build_type2(2, 2, regions, [b0, b1])
        assert g00.is_g00(data, len(data))
        w, h, rows = _png_rgba(g00.decode_g00(data))
        assert (w, h) == (2, 2)
        assert rows[0] == RED + RED
        assert rows[1] == BLUE + BLUE

    def test_part_offset_places_subregion(self):
        # 3x2，part 的 px 偏移把 1 像素写到 x=2 处
        regions = [(0, 0, 2, 1, 0, 0)]
        blk = _make_block([((2, 0, 0, 1, 2), GREEN + GREEN)])  # pw=1,ph=2
        data = _build_type2(3, 2, regions, [blk])
        w, h, rows = _png_rgba(g00.decode_g00(data))
        assert (w, h) == (3, 2)
        # x=2 处为绿，x=0/1 处保持透明（画布初始 0）
        assert rows[0][8:12] == GREEN
        assert rows[0][0:4] == b"\x00\x00\x00\x00"
        assert rows[1][8:12] == GREEN

    def test_zero_length_block_skipped(self):
        # 目录项 len<=0 时跳过该块（画布保持透明），不应报错
        regions = [(0, 0, 1, 0, 0, 0)]
        out = struct.pack("<I", 1) + struct.pack("<ii", 12, 0)  # len=0
        data = _build_type2_raw_out(2, 1, regions, out)
        w, h, rows = _png_rgba(g00.decode_g00(data))
        assert (w, h) == (2, 1)
        assert rows[0] == b"\x00\x00\x00\x00" * 2


# --------------------------------------------------------------------------
# 错误分支
# --------------------------------------------------------------------------
class TestType2Errors:
    def test_block_type_unknown(self):
        good = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        bad = bytearray(good)
        struct.pack_into("<H", bad, 0, 2)  # type != 1
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [bytes(bad)])
        with pytest.raises(g00.G00Error, match="block 类型未知"):
            g00.decode_g00(data)

    def test_part_table_overflow(self):
        good = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        bad = bytearray(good)
        struct.pack_into("<H", bad, 2, 99)  # parts 远超实际
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [bytes(bad)])
        with pytest.raises(g00.G00Error, match="part 表越界"):
            g00.decode_g00(data)

    def test_block_out_of_range(self):
        # 目录指向越界：off=4, len=99999 远超 out 长度
        out = struct.pack("<I", 1) + struct.pack("<ii", 4, 99999)
        data = _build_type2_raw_out(2, 1, [(0, 0, 1, 0, 0, 0)], out)
        with pytest.raises(g00.G00Error, match="越界"):
            g00.decode_g00(data)

    def test_block_count_mismatch(self):
        good = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [good], out_n=2)
        with pytest.raises(g00.G00Error, match="block 数不匹配"):
            g00.decode_g00(data)

    def test_block_index_missing(self):
        # 解压后不足 4 字节，无法读 block_count
        data = _build_type2_raw_out(2, 1, [(0, 0, 1, 0, 0, 0)], b"\x01\x00", us=2)
        with pytest.raises(g00.G00Error, match="block index 缺失"):
            g00.decode_g00(data)

    def test_compressed_size_mismatch(self):
        good = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [good], cs_override=5)
        with pytest.raises(g00.G00Error, match="压缩长度不匹配"):
            g00.decode_g00(data)

    def test_part_pixel_data_short(self):
        # part 声明 pw=2,ph=1 但只给 4 字节像素（应为 8）
        good = _make_block([((0, 0, 0, 2, 1), RED)])  # 只 1 像素
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [good])
        with pytest.raises(g00.G00Error, match="像素数据不足"):
            g00.decode_g00(data)


# --------------------------------------------------------------------------
# is_g00 对 type2 的判据
# --------------------------------------------------------------------------
class TestType2IsG00:
    def test_accepts_valid(self):
        good = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [good])
        assert g00.is_g00(data, len(data))

    def test_rejects_zero_regions(self):
        good = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [good], header_n=0)
        assert not g00.is_g00(data, len(data))

    def test_rejects_too_many_regions(self):
        good = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [good], header_n=5000)
        assert not g00.is_g00(data, len(data))

    def test_rejects_truncated_region_table(self):
        good = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [good])
        # 截断到 region 表都放不下 cs/us
        assert not g00.is_g00(data[:20], len(data[:20]))

    def test_rejects_partial_buffer(self):
        # 只给了头部前缀（len<ho+8），但 file_size 是完整大小：
        # is_g00 需按 file_size 判定总长，同时拒绝过短的缓冲区
        good = _make_block([((0, 0, 0, 2, 1), RED + GREEN)])
        data = _build_type2(2, 1, [(0, 0, 1, 0, 0, 0)], [good])
        assert not g00.is_g00(data[:40], len(data))


# --------------------------------------------------------------------------
# 真实 SPRB staffroll 样本（超长竖向滚动图）
# --------------------------------------------------------------------------
_REAL_DIR = r"D:/GAL/【PC】SPRB/g00"
_REAL = [
    ("ef_staffroll.g00", 1920, 28000),
    ("ef_staffroll_s.g00", 1920, 18000),
    ("RB_table_tennis_staffroll.g00", 1920, 16000),
    ("sfight_staffroll.g00", 1920, 16000),
]


@pytest.mark.parametrize("name,w,h", _REAL)
def test_real_staffroll_is_g00(name, w, h):
    """回归护栏：is_g00 必须接受这些合法超长片尾图（h=28000/18000/16000）。"""
    path = os.path.join(_REAL_DIR, name)
    if not os.path.exists(path):
        pytest.skip("真实样本不存在（CI 环境）")
    data = open(path, "rb").read()
    # 结构自洽：region_count * 2000 == height
    cnt = struct.unpack_from("<I", data, 5)[0]
    assert struct.unpack_from("<H", data, 1)[0] == w
    assert struct.unpack_from("<H", data, 3)[0] == h
    assert cnt * 2000 == h
    assert g00.is_g00(data, len(data)) is True


@pytest.mark.parametrize("name,w,h", _REAL)
def test_real_staffroll_decodes(name, w, h):
    """真实样本能被现有 decode_g00 正确解出（不依赖 is_g00，当前即应通过）。"""
    path = os.path.join(_REAL_DIR, name)
    if not os.path.exists(path):
        pytest.skip("真实样本不存在（CI 环境）")
    data = open(path, "rb").read()
    png = g00.decode_g00(data)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    pw, ph, _ = struct.unpack_from(">IIB", png, 16)
    assert (pw, ph) == (w, h)


# --------------------------------------------------------------------------
# is_g00 的 w*h>100M 像素上限守卫（纯合成，CI 可跑，不依赖真实文件）
# --------------------------------------------------------------------------
def _type2_header_only(w: int, h: int, n: int = 1) -> bytes:
    """仅够通过 is_g00 判据的最小 type2 头。

    is_g00 不做解码，只校验：type/w/h 守卫 → region_count 合法 →
    cs == total - ho。因此只需「头部 + 正确 region 表占位 + cs==total-ho」，
    无需真实压缩数据，8192×N 的超长图也能用几十字节构造，CI 友好。
    """
    head = struct.pack("<BHH", 2, w, h) + struct.pack("<I", n)
    head += b"\x00" * (24 * n)          # region 表占位（is_g00 不解析内容）
    head += struct.pack("<II", 8, 0)    # cs=8, us=0 → total-ho == 8 == cs
    return head


class TestPixelCapGuard:
    """锁住 engineer 的补丁：把 `w*h>100_000_000` 换回 `h>8192` 会立刻变红。

    这些是 CI 侧的护栏（真实样本在 CI 缺失会 skip，覆盖不到该分支）。
    """

    def test_accepts_tall_within_cap(self):
        w, h = 8192, 9000
        assert w * h == 73_728_000          # 73.7M < 100M
        data = _type2_header_only(w, h)
        assert g00.is_g00(data, len(data)) is True

    def test_rejects_over_cap(self):
        w, h = 8192, 13000
        assert w * h == 106_496_000         # 106.5M > 100M
        data = _type2_header_only(w, h)
        assert g00.is_g00(data, len(data)) is False

    def test_boundary_just_under(self):
        w, h = 8192, 12207
        assert w * h == 99_999_744          # 99.99M ≤ 100M → 放行
        assert g00.is_g00(_type2_header_only(w, h), None) is True

    def test_boundary_just_over(self):
        w, h = 8192, 12208
        assert w * h == 100_007_936         # 100.01M > 100M → 拒绝
        assert g00.is_g00(_type2_header_only(w, h), None) is False

    def test_exact_cap_allowed_strict_greater(self):
        # 守卫用严格大于：w*h 恰好 == 100M 应放行（钉死 `>` 而非 `>=`）
        w, h = 8000, 12500
        assert w * h == 100_000_000
        assert g00.is_g00(_type2_header_only(w, h), None) is True
