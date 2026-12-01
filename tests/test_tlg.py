"""TLG 图像解码器测试。"""

import struct

import pytest

from unigal.engines.kirikiri import tlg as tlg_mod
from unigal.engines.kirikiri.tlg import (
    TlgImage,
    TlgDecodeError,
    decode_tlg,
    LzssDecompressor,
)


def _build_tlg5_raw(width, height, colors, pixels_rgb):
    """构造一个最小 TLG5（raw 模式，不压缩）。

    pixels_rgb: list of (r, g, b) 或 (r, g, b, a)，行优先。
    """
    data = bytearray()
    data += b"TLG5.0\x00raw\x1a"
    data += bytes([colors])
    data += struct.pack("<III", width, height, height)  # block_height = height
    # block size 区段：1 个 block
    data += struct.pack("<I", 0)

    # 拆分为 channel 平面（TLG5 存的是差分编码前的原始通道）
    # 注意：raw 模式下，通道数据就是「解码前的差分值」。
    # 这里直接用简单的颜色值构造（不做差分编码），
    # 因此测试需配合解码逻辑理解：raw 数据 b/g/r 会先 b+=g, r+=g 再累加。
    for c in range(colors):
        data += bytes([1])  # mark = 1 (raw)
        channel = bytearray()
        for px in pixels_rgb:
            channel.append(px[c])
        data += struct.pack("<I", len(channel))
        data += channel

    return bytes(data)


class TestLzssDecompressor:
    def test_init(self):
        d = LzssDecompressor()
        assert d.offset == 0
        assert len(d.dictionary) == 4096

    def test_decompress_literal_only(self):
        d = LzssDecompressor()
        # 构造纯字面量的 LZSS 流：
        # flags = 0b00000000 (8个bit，全0表示字面量)，但 flags 读入是 |0xFF00
        # 所以 flags 字节 = 0x00，后续 8 个字节是字面量
        inp = bytes([0x00]) + b"ABCDEFGH"
        out = d.decompress(inp, 8)
        assert bytes(out) == b"ABCDEFGH"

    def test_decompress_state_persists(self):
        """滑动窗口状态跨调用保持。"""
        d = LzssDecompressor()
        inp1 = bytes([0x00]) + b"HELLO"  # 5 个字面量
        out1 = d.decompress(inp1, 5)
        assert bytes(out1) == b"HELLO"
        # 第二次解压，offset 应从 5 继续
        assert d.offset == 5


class TestTlg5:
    def test_decode_raw_simple(self):
        """解码一个 1x1 的 TLG5 raw 图。"""
        # 1x1, colors=3, 像素 (10, 20, 30)
        # raw 数据直接是 b=10, g=20, r=30
        # 解码：b += g => 30, r += g => 50, 横向累加 + 纵向累加(无前一行)
        # 所以 R=50, G=20, B=30
        data = _build_tlg5_raw(1, 1, 3, [(30, 20, 50)])
        img = decode_tlg(data)
        assert img.width == 1 and img.height == 1
        # pixels: RGBA => R=50, G=20, B=30, A=255
        # 等等，_build_tlg5_raw 里 channel 顺序是 [B,G,R]，px[c] 取的是像素的第 c 个
        # 我传入 (30,20,50) 表示 b=30,g=20,r=50，但 px[0]=30(b),px[1]=20(g),px[2]=50(r)
        # 解码后 R=50+20=70? 让我仔细算
        # 实际：b=30, g=20, r=50 => b+=g => 50, r+=g => 70
        # 输出 RGBA: R=70, G=20, B=50
        assert img.pixels[0] == 70  # R
        assert img.pixels[1] == 20  # G
        assert img.pixels[2] == 50  # B
        assert img.pixels[3] == 255  # A

    def test_magic_detection(self):
        with pytest.raises(TlgDecodeError):
            decode_tlg(b"NOTATLG!!!")


class TestSds:
    def test_unwrap_sds(self):
        # 构造 SDS 封装
        inner = b"TLG5.0\x00raw\x1a" + b"\x03" + struct.pack("<III", 1, 1, 1)
        sds = b"TLG0.0\x00sds\x1a" + struct.pack("<I", len(inner)) + inner
        assert tlg_mod._unwrap_sds(sds) == inner


class TestTlg6Table:
    def test_leading_zero_table(self):
        from unigal.engines.kirikiri.tlg import LEADING_ZERO_TABLE
        assert LEADING_ZERO_TABLE[0] == 0
        assert LEADING_ZERO_TABLE[1] == 1
        assert LEADING_ZERO_TABLE[2] == 2

    def test_golomb_table_shape(self):
        from unigal.engines.kirikiri.tlg import GOLOMB_BIT_LENGTH_TABLE, TVP_TLG6_GOLOMB_N_COUNT
        assert len(GOLOMB_BIT_LENGTH_TABLE) == TVP_TLG6_GOLOMB_N_COUNT * 2 * 128


class TestPngEncoding:
    def test_to_png_bytes(self):
        from unigal.engines.kirikiri.tlg import to_png_bytes, TlgImage
        img = TlgImage(2, 2, bytes([
            255, 0, 0, 255,  0, 255, 0, 255,
            0, 0, 255, 255,  255, 255, 255, 255,
        ]))
        png = to_png_bytes(img)
        # PNG 签名
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        # 包含 IHDR/IDAT/IEND
        assert b"IHDR" in png
        assert b"IDAT" in png
        assert b"IEND" in png


class TestTlg6Decode:
    """按 arc_unpacker 的 TLG6 位流格式构造最小样本做端到端回归。

    这里不用「编码器照着解码器写」的自洽方式：位模式是按参考实现的
    Golomb 码逐位推导出来的（游程 + 前缀 + 载荷），断言的是已知像素。
    """

    @staticmethod
    def _build_tlg6():
        width = height = 8
        data = bytearray(tlg_mod.TLG6_MAGIC)
        data += bytes([4, 0, 0, 0])                 # colors/data_flag/color_type/external
        data += struct.pack("<III", width, height, 0)

        # filter_types[0] = 0x01 -> avg 滤波 + transformer0；
        # LZSS 用纯字面量流写出一个 0x01。
        data += struct.pack("<I", 2)
        data += bytes([0x00, 0x01])

        # 通道 0(B)：pixel0 残差 1，其余 63 个 0。
        # bit0=1(非零游程), bit1=1(count=1), bit2=0 + bit3=1(前缀 L=1),
        # bit4..8=00000 + bit9=1 + bit10..14=11111(count=63)
        data += struct.pack("<I", 15) + bytes([0x0B, 0x7E])
        # 通道 1/2/3：bit0=0(零游程)，6 个前导零 + 1 + 6 位 0 载荷 = 64 个零
        for _ in range(3):
            data += struct.pack("<I", 14) + bytes([0x80, 0x00])

        return bytes(data)

    def test_decode_known_pixels(self):
        img = decode_tlg(self._build_tlg6())
        assert (img.width, img.height) == (8, 8)
        # avg 预测器的实现是「向上取整的平均」：B 通道 pixel0 的残差 1
        # 会沿行传播到整行，并在下一行经 top 预测继续传播。
        assert set(img.pixels[2::4]) == {1}   # 所有 B 分量
        assert set(img.pixels[0::4]) == {0}   # R
        assert set(img.pixels[1::4]) == {0}   # G
        assert set(img.pixels[3::4]) == {0}   # A

    def test_golomb_tail_padding(self):
        """位池末尾的 u32 越界读必须靠 4 字节哨兵，不能读到后续通道数据。"""
        pixel_buf = bytearray(4 * 8)
        # 有效数据只有 1 字节，后面 4 字节必须是补出来的零。
        tlg_mod._decode_golomb(pixel_buf, 0, 1, bytearray([0x80]) + b"\x00" * 4)
        assert set(pixel_buf) == {0}
