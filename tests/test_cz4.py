"""Key 社 CZ 图片解码测试。"""

from __future__ import annotations

import os
import struct

import pytest
from tests._samples import resolve_env

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from unigal.engines.keypak import cz4  # noqa: E402


def _cz4_header(width: int, height: int, bpp: int = 32) -> bytes:
    h = bytearray(0x24)
    h[0:4] = b"CZ4\x00"
    struct.pack_into("<I", h, 4, 0x24)
    struct.pack_into("<HHH", h, 8, width, height, bpp)
    return bytes(h)


def _cz4_literal(bgra: bytes) -> bytes:
    """把最多 2 字节的 BGRA 数据编码成全字面量的单块 CZ4。"""
    # 每 2 字节一个 word：低字节数据，高字节 ctl=0
    words = bytearray()
    for i in range(0, len(bgra), 2):
        words.append(bgra[i])
        words.append(0)
        if i + 1 < len(bgra):
            words.append(bgra[i + 1])
            words.append(0)
    packed_words = len(words) // 2
    return (
        struct.pack("<I", 1)
        + struct.pack("<II", packed_words, len(bgra))
        + bytes(words)
    )


class TestCzDetection:
    def test_is_cz(self):
        assert cz4.is_cz(b"CZ4\x00" + b"\x00" * 32)
        assert cz4.is_cz(b"CZ0\x00" + b"\x00" * 32)
        assert not cz4.is_cz(b"PNG\x00" + b"\x00" * 32)
        assert not cz4.is_cz(b"CZ4")  # 太短

    def test_decode_rejects_non_cz(self):
        with pytest.raises(cz4.CzError):
            cz4.decode_cz(b"not a cz image")


class TestCz4Decode:
    def test_1x1_literal(self):
        # 1x1 BGRA = 4 字节；third=(1+2)//3=1，y=0 % 1 == 0 不滤波
        data = _cz4_header(1, 1) + _cz4_literal(b"\x10\x20\x30\x40")
        img = cz4.decode_cz(data)
        assert (img.width, img.height, img.version) == (1, 1, 4)
        assert img.rgba == b"\x10\x20\x30\x40"  # CZ4 RGB 平面保持 RGB

    def test_3x1_delta(self):
        # CZ4 内部布局：RGB 平面（3*3=9 字节）+ alpha 平面（3 字节）
        # 3 像素宽、1 行：third=(1+2)//3=1，y=0 不滤波
        plane = bytes([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 30])
        data = _cz4_header(3, 1) + _cz4_literal(plane)
        img = cz4.decode_cz(data)
        assert len(img.rgba) == 3 * 4
        assert img.rgba[:8] == b"\x01\x02\x03\x0a\x04\x05\x06\x14"

    def test_truncated_block(self):
        data = _cz4_header(1, 1)
        data += struct.pack("<I", 1) + struct.pack("<II", 2, 4) + b"\x01\x00"
        with pytest.raises(cz4.CzError):
            cz4.decode_cz(data)

    def test_bad_bpp(self):
        h = bytearray(_cz4_header(1, 1))
        struct.pack_into("<H", h, 12, 24)
        with pytest.raises(cz4.CzError):
            cz4.decode_cz(bytes(h))


class TestPngEncoding:
    def test_png_signature_and_ihdr(self):
        img = cz4.CzImage(1, 1, b"\xFF\x00\x00\xFF", 4)
        png = cz4.to_png(img)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack_from(">II", png, 16) == (1, 1)
        assert png[-12:-8] == struct.pack(">I", 0)  # IEND 长度

    def test_png_is_decodable(self):
        # Pillow 是可选的验证依赖：CI 的 [dev] 未装时跳过，
        # 不能让 ImportError 在收集期弄挂整个 test run
        # （1.4.0~1.4.3 CI 五平台持续失败就是这个原因）。
        Image = pytest.importorskip("PIL.Image")
        import io
        img = cz4.CzImage(2, 1, b"\xFF\x00\x00\xFF\x00\xFF\x00\xFF", 4)
        png = cz4.to_png(img)
        decoded = Image.open(io.BytesIO(png)).convert("RGBA")
        assert decoded.size == (2, 1)
        # Pillow 14 移除 getdata()，新 API 为 get_flattened_data()；兼容旧版
        pixels = getattr(decoded, "get_flattened_data", decoded.getdata)
        assert list(pixels()) == [(255, 0, 0, 255), (0, 255, 0, 255)]


class TestRealSample:
    """真实样本可用时验证 CZ4 端到端（环境未安装游戏则跳过）。"""

    SAMPLE = resolve_env("UNIGAL_SAMPLE_CZ4")

    @pytest.mark.skipif(
        not os.path.exists(SAMPLE), reason="真实 CZ4 样本不可用"
    )
    def test_real_cz4(self):
        data = open(self.SAMPLE, "rb").read()
        img = cz4.decode_cz(data)
        assert (img.width, img.height, img.version) == (1920, 1080, 4)
        png = cz4.to_png(img)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(png) > 100_000
