"""PSB 压缩壳（MDF / PSZ）支持测试。

`mdf\\0` 是 M2 DeFlate 压缩壳（不是「PSB v2」）：壳内仍是标准 PSB v3。
本文件用合成 PSB（以及本机有真实样本时的真实 pimg）验证剥壳与解析链路。
"""

from __future__ import annotations

import struct
import zlib

import pytest
from tests._samples import resolve_env
from tests.test_psb import PNG_MAGIC, build_psb

from unigal import default_registry
from unigal.core.orchestrator import Orchestrator
from unigal.engines.kirikiri import pimg as pimg_mod
from unigal.engines.kirikiri import psb


def wrap_mdf(psb_bytes: bytes, *, magic: bytes = b"mdf\x00") -> bytes:
    """按 M2 DeFlate 壳布局打包：magic + 原始大小(u32) + zlib 流。"""
    return magic + struct.pack("<I", len(psb_bytes)) + zlib.compress(psb_bytes)


def wrap_psz(psb_bytes: bytes, *, magic: bytes = b"PSZ\x00") -> bytes:
    """按 PSZ 壳布局打包：magic + 压缩后大小 + 原始大小 + 0 + zlib 流。"""
    stream = zlib.compress(psb_bytes)
    comp_size = 16 + len(stream)
    return magic + struct.pack("<III", comp_size, len(psb_bytes), 0) + stream


class TestUnwrapShell:
    def test_plain_psb_is_identity(self):
        data = build_psb([("AA", PNG_MAGIC + b"x")])
        assert psb.unwrap_shell(data) == data
        assert not psb.is_shell(data)
        assert psb.is_psb(data)

    def test_mdf_roundtrip(self):
        data = build_psb([("AA", PNG_MAGIC + b"x" * 100)])
        wrapped = wrap_mdf(data)
        assert psb.is_shell(wrapped)
        assert not psb.is_psb(wrapped)
        assert psb.unwrap_shell(wrapped) == data

    def test_psz_roundtrip(self):
        data = build_psb([("AA", PNG_MAGIC + b"y" * 200)])
        wrapped = wrap_psz(data)
        assert psb.is_shell(wrapped)
        assert psb.unwrap_shell(wrapped) == data

    def test_shell_magic_case_insensitive(self):
        data = build_psb([("AA", PNG_MAGIC + b"x")])
        assert psb.is_shell(b"MDF\x00" + b"\x00" * 8)
        assert psb.unwrap_shell(wrap_mdf(data, magic=b"MDF\x00")) == data
        assert psb.unwrap_shell(wrap_psz(data, magic=b"psz\x00")) == data

    def test_bad_zlib_raises(self):
        bad = b"mdf\x00" + struct.pack("<I", 10) + b"not zlib data"
        with pytest.raises(psb.PsbFormatError, match="解压失败"):
            psb.unwrap_shell(bad)

    def test_size_mismatch_raises(self):
        data = build_psb([("AA", PNG_MAGIC + b"x")])
        bad = b"mdf\x00" + struct.pack("<I", len(data) + 1) + zlib.compress(data)
        with pytest.raises(psb.PsbFormatError, match="原始大小"):
            psb.unwrap_shell(bad)

    def test_truncated_headers_raise(self):
        with pytest.raises(psb.PsbFormatError, match="过短"):
            psb.unwrap_shell(b"mdf\x00\x01")
        with pytest.raises(psb.PsbFormatError, match="过短"):
            psb.unwrap_shell(b"PSZ\x00" + b"\x00" * 8)

    def test_zero_orig_size_skips_length_check(self):
        data = build_psb([("AA", PNG_MAGIC + b"x")])
        wrapped = b"mdf\x00" + struct.pack("<I", 0) + zlib.compress(data)
        assert psb.unwrap_shell(wrapped) == data


class TestParseThroughShell:
    def test_parse_psb_accepts_mdf(self):
        data = build_psb([("Aa", PNG_MAGIC + b"1"), ("Ab", PNG_MAGIC + b"2")])
        index = psb.parse_psb(wrap_mdf(data))
        assert [c.name for c in index.chunks] == ["Aa", "Ab"]
        assert index.header.version == 3

    def test_read_header_accepts_psz(self):
        data = build_psb([("Aa", PNG_MAGIC + b"1")])
        header = psb.read_header(wrap_psz(data))
        assert header.version == 3

    def test_pimg_decode_accepts_shell(self):
        data = build_psb([("AA", PNG_MAGIC + b"payload")])
        images = pimg_mod.decode_pimg(wrap_mdf(data))
        assert len(images) == 1
        assert images[0].png == PNG_MAGIC + b"payload"

    def test_decode_all_accepts_shell(self):
        data = build_psb([("AA", PNG_MAGIC + b"payload")])
        images, layout = pimg_mod.decode_pimg_all(wrap_psz(data))
        assert len(images) == 1
        assert layout is None  # 合成容器没有值树

    def test_garbage_inside_shell_fails_cleanly(self):
        garbage = b"\x00" * 64
        wrapped = wrap_mdf(garbage)
        with pytest.raises(psb.PsbFormatError, match="不是 PSB 容器"):
            psb.parse_psb(wrapped)


class TestAdapterShellInput:
    def test_can_handle_wrapped_pimg(self, tmp_path):
        data = build_psb([("AA", PNG_MAGIC + b"x")])
        adapter = default_registry().get("kirikiri")
        for name, wrapped in (("mdf.pimg", wrap_mdf(data)), ("psz.pimg", wrap_psz(data))):
            p = tmp_path / name
            p.write_bytes(wrapped)
            assert adapter.can_handle(p), name

    def test_unpack_mdf_wrapped_pimg(self, tmp_path):
        data = build_psb([("AA", PNG_MAGIC + b"payload")])
        p = tmp_path / "ev001.pimg"
        p.write_bytes(wrap_mdf(data))

        out = tmp_path / "out"
        result = Orchestrator(default_registry()).unpack(p, out)

        assert result.engine_name == "Kirikiri"
        assert result.total == 1
        assert (out / "ev001.png").read_bytes() == PNG_MAGIC + b"payload"
        assert result.failed == 0

    def test_list_entries_mdf_wrapped(self, tmp_path):
        data = build_psb([("Aa", b"1" * 10), ("Ab", b"2" * 20)])
        p = tmp_path / "x.pimg"
        p.write_bytes(wrap_psz(data))

        entries = Orchestrator(default_registry()).list_entries(p)
        assert [e.name for e in entries] == ["x_Aa.png", "x_Ab.png"]
        assert [e.uncompressed_size for e in entries] == [10, 20]


REAL_SAMPLE = resolve_env("UNIGAL_SAMPLE_PIMG_LAYERED")


@pytest.mark.skipif(not REAL_SAMPLE.exists(), reason="缺少真实 pimg 样本")
class TestRealSampleShell:
    def test_mdf_wrapped_real_pimg_decodes_identically(self):
        data = REAL_SAMPLE.read_bytes()
        original = pimg_mod.decode_pimg(data)
        wrapped = pimg_mod.decode_pimg(wrap_mdf(data))

        assert len(wrapped) == len(original)
        assert [i.name for i in wrapped] == [i.name for i in original]
        assert [i.png for i in wrapped] == [i.png for i in original]
        assert psb.parse_tree(wrap_mdf(data)) == psb.parse_tree(data)
