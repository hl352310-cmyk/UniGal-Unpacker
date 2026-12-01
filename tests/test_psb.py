"""PSB v3 容器解析与 pimg 解码测试。

合成样本由本文件的 ``build_psb`` 构造，格式细节与真实文件一致：
头部 44 字节 + 名字表 + 字符串池 + 块偏移表 + 块长度表 + 块数据。
真实样本（千恋万花 pimg）存在时额外跑一组端到端校验。
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

import pytest

from unigal import default_registry
from unigal.core.orchestrator import Orchestrator
from unigal.engines.kirikiri import pimg as pimg_mod
from unigal.engines.kirikiri import psb


# --------------------------------------------------------------------------
# 构造 PSB v3
# --------------------------------------------------------------------------
def enc_int(value: int) -> bytes:
    """PSB 整数：小值单字节，否则 ``0x0C+宽度`` + 定宽小端。"""
    if value < 0x0C:
        return bytes([value])
    width = max(1, (value.bit_length() + 7) // 8)
    return bytes([0x0C + width]) + value.to_bytes(width, "little")


def enc_int_array(values: list[int]) -> bytes:
    """PSB 整数数组：首字节编码 count 宽度，随后 count、宽度标记、定宽值。"""
    if not values:
        return bytes([0x0D, 0, 0x0D])
    width = max(1, max(v.bit_length() + 7 for v in values) // 8)
    count_width = max(1, (len(values).bit_length() + 7) // 8)
    out = bytearray([0x0C + count_width])
    out += len(values).to_bytes(count_width, "little")
    out.append(0x0C + width)
    for v in values:
        out += v.to_bytes(width, "little")
    return bytes(out)


def build_psb(chunks: list[tuple[str, bytes]]) -> bytes:
    """按真实布局拼一个 PSB v3。"""
    names = [n for n, _ in chunks]
    payloads = [p for _, p in chunks]

    strings = b""
    name_offsets: list[int] = []
    for n in names:
        name_offsets.append(len(strings))
        strings += n.encode("utf-8") + b"\x00"

    names_tbl = enc_int_array(name_offsets)

    relatives: list[int] = []
    acc = 0
    for p in payloads:
        relatives.append(acc)
        acc += len(p)
    lengths = [len(p) for p in payloads]

    offsets_tbl = enc_int_array(relatives)
    lengths_tbl = enc_int_array(lengths)

    names_off = 44
    strings_off = names_off + len(names_tbl)
    offsets_off = strings_off + len(strings)
    lengths_off = offsets_off + len(offsets_tbl)
    data_off = lengths_off + len(lengths_tbl)

    header = bytearray(44)
    header[0:4] = psb.MAGIC
    struct.pack_into("<I", header, 4, 3)
    struct.pack_into("<I", header, 8, 44)
    struct.pack_into("<I", header, 12, 44)
    struct.pack_into("<I", header, 16, names_off)
    struct.pack_into("<I", header, 20, strings_off)
    struct.pack_into("<I", header, 24, offsets_off)
    struct.pack_into("<I", header, 28, lengths_off)
    struct.pack_into("<I", header, 32, data_off)
    struct.pack_into("<I", header, 36, data_off)  # 值树入口（未解析）
    struct.pack_into("<I", header, 40, 0)

    return (
        bytes(header)
        + names_tbl
        + strings
        + offsets_tbl
        + lengths_tbl
        + b"".join(payloads)
    )


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class TestPsbInt:
    @pytest.mark.parametrize("value", [0, 1, 5, 11])
    def test_small_single_byte(self, value):
        data = enc_int(value)
        assert len(data) == 1
        got, pos = psb.read_int(data, 0)
        assert (got, pos) == (value, 1)

    @pytest.mark.parametrize("value", [12, 255, 256, 65535, 70000, 2**32 - 1])
    def test_variable_width_roundtrip(self, value):
        data = enc_int(value)
        got, pos = psb.read_int(data, 0)
        assert got == value
        assert pos == len(data)

    def test_array_roundtrip(self):
        values = [0, 1, 300, 70000]
        data = enc_int_array(values)
        got, pos = psb.read_int_array(data, 0)
        assert got == values
        assert pos == len(data)

    def test_empty_array(self):
        data = enc_int_array([])
        got, _pos = psb.read_int_array(data, 0)
        assert got == []

    def test_two_byte_count(self):
        # 超过 255 项时 count 占 2 字节；真实样本里 128 层的大 CG 就是这种
        values = list(range(300))
        data = enc_int_array(values)
        assert data[0] == 0x0E  # count 宽度 2
        got, pos = psb.read_int_array(data, 0)
        assert got == values
        assert pos == len(data)

    def test_one_byte_count(self):
        values = [1, 2, 3]
        data = enc_int_array(values)
        assert data[0] == 0x0D  # count 宽度 1
        got, _ = psb.read_int_array(data, 0)
        assert got == values

    def test_bad_array_mark(self):
        with pytest.raises(psb.PsbFormatError):
            psb.read_int_array(b"\x01\x02\x03", 0)

    def test_truncated_int(self):
        # 声明 4 字节但只剩 1 字节
        with pytest.raises(psb.PsbFormatError):
            psb.read_int(b"\x10\x01", 0)


class TestPsbParse:
    def test_single_chunk(self):
        data = build_psb([("AA", b"hello")])
        index = psb.parse_psb(data)

        assert index.header.version == 3
        assert len(index.chunks) == 1
        chunk = index.chunks[0]
        assert chunk.name == "AA"
        assert chunk.length == 5
        assert data[chunk.offset:chunk.end] == b"hello"

    def test_multi_chunk_offsets_are_cumulative(self):
        payloads = [("Aa", b"x" * 10), ("Ab", b"y" * 20), ("Ac", b"z" * 30)]
        data = build_psb(payloads)
        index = psb.parse_psb(data)

        assert [c.name for c in index.chunks] == ["Aa", "Ab", "Ac"]
        assert [c.relative_offset for c in index.chunks] == [0, 10, 30]
        for chunk, (_, payload) in zip(index.chunks, payloads):
            assert data[chunk.offset:chunk.end] == payload

    def test_names_pool(self):
        data = build_psb([("Bc", b"1"), ("Bb", b"22")])
        index = psb.parse_psb(data)
        assert index.names == ("Bc", "Bb")

    def test_chunk_data_ends_at_eof(self):
        data = build_psb([("A", b"12345"), ("B", b"6789")])
        index = psb.parse_psb(data)
        assert index.chunks[-1].end == len(data)

    def test_not_psb(self):
        assert not psb.is_psb(b"XP3\r\n \n\x1a")
        with pytest.raises(psb.PsbFormatError):
            psb.parse_psb(b"NOTPSB" * 10)

    def test_unsupported_version(self):
        data = bytearray(build_psb([("A", b"x")]))
        struct.pack_into("<I", data, 4, 4)
        with pytest.raises(psb.PsbFormatError, match="版本"):
            psb.parse_psb(bytes(data))

    def test_truncated_header(self):
        with pytest.raises(psb.PsbFormatError):
            psb.parse_psb(b"PSB\x00" + b"\x00" * 10)

    def test_chunk_out_of_bounds(self):
        data = bytearray(build_psb([("A", b"x" * 100)]))
        # 把长度表改成 99999：长度表紧跟偏移表之后，直接改块数据前的计数不易定位，
        # 这里改为截断文件，让「块越界」被触发
        with pytest.raises(psb.PsbFormatError):
            psb.parse_psb(bytes(data[:-50]))


class TestPimgDecode:
    def test_png_passthrough(self):
        payload = PNG_MAGIC + b"fake-png-body"
        data = build_psb([("AA", payload)])
        images = pimg_mod.decode_pimg(data)

        assert len(images) == 1
        img = images[0]
        assert img.kind == "png"
        assert img.png == payload
        assert img.extra["passthrough"] is True

    def test_unknown_payload_recorded(self):
        data = build_psb([("AA", b"????unknown")])
        images = pimg_mod.decode_pimg(data)
        assert images[0].kind == "unknown"
        assert images[0].png is None
        assert images[0].error

    def test_mixed_chunks(self):
        data = build_psb(
            [("AA", PNG_MAGIC + b"1"), ("AB", b"garbage"), ("AC", PNG_MAGIC + b"3")]
        )
        images = pimg_mod.decode_pimg(data)
        assert [im.ok for im in images] == [True, False, True]

    def test_sniff_magic(self):
        assert pimg_mod.sniff_magic(b"TLG0.0\x00sds\x1a....") == "tlg0"
        assert pimg_mod.sniff_magic(b"TLG5.0\x00raw\x1a....") == "tlg5"
        assert pimg_mod.sniff_magic(PNG_MAGIC + b"x") == "png"
        assert pimg_mod.sniff_magic(b"\xff\xd8\xff\xe0") == "jpeg"
        assert pimg_mod.sniff_magic(b"\x00\x00") == "unknown"


class TestPimgAsEngineInput:
    """pimg 能作为独立输入交给 Kirikiri 适配器。"""

    def test_can_handle(self, tmp_path):
        p = tmp_path / "ev001.pimg"
        p.write_bytes(build_psb([("AA", PNG_MAGIC + b"x")]))
        adapter = default_registry().get("kirikiri")
        assert adapter.can_handle(p)

        fake = tmp_path / "fake.pimg"
        fake.write_bytes(b"not a psb at all")
        assert not adapter.can_handle(fake)

    def test_detect_and_unpack(self, tmp_path):
        p = tmp_path / "ev001.pimg"
        p.write_bytes(build_psb([("AA", PNG_MAGIC + b"payload")]))

        orch = Orchestrator(default_registry())
        out = tmp_path / "out"
        result = orch.unpack(p, out)

        assert result.engine_name == "Kirikiri"
        assert result.total == 1
        assert (out / "ev001.png").read_bytes() == PNG_MAGIC + b"payload"

    def test_multi_chunk_names(self, tmp_path):
        p = tmp_path / "layered.pimg"
        p.write_bytes(
            build_psb(
                [
                    ("Ac", PNG_MAGIC + b"base"),
                    ("Aa", PNG_MAGIC + b"diff1"),
                    ("Ab", PNG_MAGIC + b"diff2"),
                ]
            )
        )
        orch = Orchestrator(default_registry())
        out = tmp_path / "out"
        result = orch.unpack(p, out)

        assert result.total == 3
        assert (out / "layered_Ac.png").read_bytes() == PNG_MAGIC + b"base"
        assert (out / "layered_Aa.png").read_bytes() == PNG_MAGIC + b"diff1"
        assert (out / "layered_Ab.png").read_bytes() == PNG_MAGIC + b"diff2"

    def test_list_chunks(self, tmp_path):
        p = tmp_path / "x.pimg"
        p.write_bytes(build_psb([("Aa", b"1" * 10), ("Ab", b"2" * 20)]))

        orch = Orchestrator(default_registry())
        entries = orch.list_entries(p)
        assert [e.name for e in entries] == ["x_Aa.png", "x_Ab.png"]
        assert [e.uncompressed_size for e in entries] == [10, 20]

    def test_classifies_as_event_cg(self, tmp_path):
        from unigal.core.models import ResourceKind

        p = tmp_path / "ev204_a.pimg"
        p.write_bytes(build_psb([("AA", PNG_MAGIC + b"x")]))
        result = Orchestrator(default_registry()).unpack(p, tmp_path / "out")
        assert result.items[0].kind is ResourceKind.EVENT_CG

    def test_broken_psb_warns(self, tmp_path):
        p = tmp_path / "bad.pimg"
        p.write_bytes(psb.MAGIC + b"\x03\x00\x00\x00" + b"\x00" * 32)

        orch = Orchestrator(default_registry())
        result = orch.unpack(p, tmp_path / "out")
        assert result.total == 0
        assert result.warnings


# --------------------------------------------------------------------------
# 真实样本（千恋万花 pimg）；样本不在时跳过
# --------------------------------------------------------------------------
REAL_SAMPLE = Path(
    os.environ.get(
        "UNIGAL_SAMPLE_PIMG",
        r"D:\UniGal-samples\pimg\ev204_a.pimg",
    )
)

#: 带分层信息的样本（多块 + 值树里的层对象）
REAL_LAYERED = Path(
    os.environ.get(
        "UNIGAL_SAMPLE_PIMG_LAYERED",
        r"D:\GAL\(無修正ゲーム) 千恋万花 中国語版\unencrypted\ev113_mm.pimg",
    )
)


@pytest.mark.skipif(not REAL_SAMPLE.exists(), reason="缺少真实 pimg 样本")
class TestRealSample:
    def test_header(self):
        data = REAL_SAMPLE.read_bytes()
        index = psb.parse_psb(data)
        assert index.header.version == 3
        assert index.chunks

    def test_chunks_cover_data_area_exactly(self):
        data = REAL_SAMPLE.read_bytes()
        index = psb.parse_psb(data)
        base = index.header.field("chunk_data")
        assert sum(c.length for c in index.chunks) == len(data) - base
        assert index.chunks[-1].end == len(data)

    def test_decode_to_png(self):
        data = REAL_SAMPLE.read_bytes()
        images = pimg_mod.decode_pimg(data)
        assert images and all(im.ok for im in images)
        for im in images:
            assert im.kind in ("tlg0", "tlg5", "tlg6")
            assert im.png.startswith(PNG_MAGIC)
            assert im.width and im.height

    def test_unpack_end_to_end(self, tmp_path):
        orch = Orchestrator(default_registry())
        result = orch.unpack(REAL_SAMPLE, tmp_path / "out")
        assert result.total == 1
        png = Path(result.items[0].path)
        assert png.suffix == ".png"
        assert png.read_bytes()[:8] == PNG_MAGIC


# --------------------------------------------------------------------------
# 值树与图层合成
# --------------------------------------------------------------------------
class TestTree:
    def test_real_tree_parses(self):
        if not REAL_SAMPLE.exists():
            pytest.skip("缺少真实样本")
        tree = psb.parse_tree(REAL_SAMPLE.read_bytes())
        assert isinstance(tree, dict) and tree

    def test_tree_has_spans(self):
        if not REAL_SAMPLE.exists():
            pytest.skip("缺少真实样本")
        tree, spans = psb.parse_tree(REAL_SAMPLE.read_bytes(), with_spans=True)
        assert set(spans) == set(tree)
        for start, end in spans.values():
            assert 0 <= start < end

    def test_value_at_rejects_outside_range(self):
        if not REAL_SAMPLE.exists():
            pytest.skip("缺少真实样本")
        data = REAL_SAMPLE.read_bytes()
        with pytest.raises(psb.PsbFormatError):
            psb.parse_value_at(data, 8)


def _solid(width, height, rgba):
    from unigal.engines.kirikiri.tlg import TlgImage

    return TlgImage(width=width, height=height, pixels=bytes(rgba) * (width * height))


class TestCompositing:
    def test_single_layer(self):
        from unigal.engines.kirikiri.pimg import PimgLayer, PimgLayout, composite_png

        img = _solid(2, 2, (10, 20, 30, 255))
        layout = PimgLayout(2, 2, [PimgLayer(index=0, image=img, depth=0)])
        png = composite_png(layout)
        assert png.startswith(b"\x89PNG")

    def test_back_layer_drawn_first(self):
        """depth 大的先画（在底层），depth 小的后画（盖在上面）。"""
        from unigal.engines.kirikiri.pimg import PimgLayer, PimgLayout, _blend_into

        back = _solid(2, 2, (255, 0, 0, 255))
        front = _solid(2, 2, (0, 0, 255, 255))
        layout = PimgLayout(
            2, 2,
            [
                PimgLayer(index=0, image=front, depth=0),
                PimgLayer(index=1, image=back, depth=5),
            ],
        )
        canvas = bytearray(2 * 2 * 4)
        for layer in sorted(layout.layers, key=lambda L: (-L.depth, L.index)):
            _blend_into(canvas, 2, 2, layer)
        assert tuple(canvas[0:4]) == (0, 0, 255, 255)

    def test_offset_placement(self):
        from unigal.engines.kirikiri.pimg import PimgLayer, PimgLayout, _blend_into

        img = _solid(1, 1, (0, 255, 0, 255))
        layout = PimgLayout(3, 1, [PimgLayer(index=0, image=img, left=2, top=0, depth=0)])
        canvas = bytearray(3 * 4)
        _blend_into(canvas, 3, 1, layout.layers[0])
        assert tuple(canvas[8:12]) == (0, 255, 0, 255)   # 落在地 3 列
        assert canvas[0:4] == bytes(4)                   # 其余保持透明

    def test_clipping_outside_canvas(self):
        from unigal.engines.kirikiri.pimg import PimgLayer, PimgLayout, _blend_into

        img = _solid(2, 2, (255, 255, 255, 255))
        layout = PimgLayout(1, 1, [PimgLayer(index=0, image=img, left=-1, top=-1, depth=0)])
        canvas = bytearray(1 * 4)
        _blend_into(canvas, 1, 1, layout.layers[0])       # 不应抛异常
        assert tuple(canvas[0:4]) == (255, 255, 255, 255)

    def test_opacity(self):
        from unigal.engines.kirikiri.pimg import PimgLayer, PimgLayout, _blend_into

        img = _solid(1, 1, (255, 255, 255, 255))
        layout = PimgLayout(1, 1, [PimgLayer(index=0, image=img, opacity=128, depth=0)])
        canvas = bytearray(4)
        _blend_into(canvas, 1, 1, layout.layers[0])
        assert 120 <= canvas[0] <= 135


class TestLayerExtraction:
    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_layers_have_geometry(self):
        from unigal.engines.kirikiri.pimg import decode_layers

        layout = decode_layers(REAL_LAYERED.read_bytes())
        assert layout is not None
        assert layout.width > 0 and layout.height > 0
        assert layout.layers
        for layer in layout.layers:
            assert layer.image.width > 0
            assert 0 <= layer.opacity <= 255

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_groups_by_chunk_prefix(self):
        from unigal.engines.kirikiri.pimg import decode_layers

        layout = decode_layers(REAL_LAYERED.read_bytes())
        groups = layout.sets()
        assert groups
        for name, items in groups.items():
            assert name
            # 绘制顺序：depth 大的在前（底层）
            depths = [L.depth for L in items]
            assert depths == sorted(depths, reverse=True)

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_render_sets_produces_png(self):
        from unigal.engines.kirikiri.pimg import decode_layers, render_sets

        layout = decode_layers(REAL_LAYERED.read_bytes())
        rendered = render_sets(layout)
        assert rendered
        for png in rendered.values():
            assert png.startswith(b"\x89PNG")

    def test_synthetic_without_tree_returns_none(self):
        from unigal.engines.kirikiri.pimg import decode_layers

        data = build_psb([("AA", PNG_MAGIC + b"x")])
        assert decode_layers(data) is None


class TestGrouping:
    """分组与层-块对应关系的回归测试（都踩过坑）。"""

    def _layer(self, name, w, h, depth, left=0, top=0):
        from unigal.engines.kirikiri.pimg import PimgLayer

        return PimgLayer(
            index=depth, image=_solid(w, h, (0, 0, 0, 255)),
            chunk_name=name, left=left, top=top, depth=depth,
        )

    def test_sets_split_on_full_canvas_layer(self):
        """每个版本以一层满画布底图收尾，据此切分——不依赖块名。"""
        from unigal.engines.kirikiri.pimg import PimgLayout

        layers = [
            self._layer("Aa", 10, 10, 0),
            self._layer("Ab", 100, 100, 1),   # A 版底图
            self._layer("背", 10, 10, 2),     # 中文块名也要能分对
            self._layer("背景", 100, 100, 3), # B 版底图
        ]
        layout = PimgLayout(100, 100, layers)
        groups = layout.sets()
        assert len(groups) == 2
        sizes = sorted(len(g) for g in groups.values())
        assert sizes == [2, 2]

    def test_trailing_layers_without_base_still_grouped(self):
        from unigal.engines.kirikiri.pimg import PimgLayout

        layout = PimgLayout(100, 100, [self._layer("Aa", 10, 10, 0)])
        groups = layout.sets()
        assert len(groups) == 1
        assert len(next(iter(groups.values()))) == 1

    def test_draw_order_is_far_to_near(self):
        from unigal.engines.kirikiri.pimg import PimgLayout

        layout = PimgLayout(
            100, 100,
            [self._layer("Aa", 10, 10, 0), self._layer("Ab", 100, 100, 1)],
        )
        items = next(iter(layout.sets().values()))
        assert [L.depth for L in items] == [1, 0]   # 底图先画

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_layer_chunk_mapping_is_one_to_one(self):
        """层与块必须一一对应，早期用块号换算会撞车导致同一块被贴两次。"""
        from unigal.engines.kirikiri.pimg import decode_layers

        layout = decode_layers(REAL_LAYERED.read_bytes())
        names = [L.chunk_name for L in layout.layers]
        assert len(names) == len(set(names)), f"块被重复使用: {names}"

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_every_group_has_exactly_one_base(self):
        from unigal.engines.kirikiri.pimg import decode_layers

        layout = decode_layers(REAL_LAYERED.read_bytes())
        for name, items in layout.sets().items():
            bases = [
                L for L in items
                if L.width >= layout.width and L.height >= layout.height
            ]
            assert len(bases) == 1, f"{name} 组底图数 {len(bases)}"


class TestGrouping:
    """分组与层-块对应关系的回归测试（都踩过坑）。"""

    def _layer(self, name, w, h, depth, left=0, top=0):
        from unigal.engines.kirikiri.pimg import PimgLayer

        return PimgLayer(
            index=depth, image=_solid(w, h, (0, 0, 0, 255)),
            chunk_name=name, left=left, top=top, depth=depth,
        )

    def test_sets_split_on_full_canvas_layer(self):
        """每个版本以一层满画布底图收尾，据此切分——不依赖块名。"""
        from unigal.engines.kirikiri.pimg import PimgLayout

        layers = [
            self._layer("Aa", 10, 10, 0),
            self._layer("Ab", 100, 100, 1),   # A 版底图
            self._layer("背", 10, 10, 2),     # 中文块名也要能分对
            self._layer("背景", 100, 100, 3), # B 版底图
        ]
        layout = PimgLayout(100, 100, layers)
        groups = layout.sets()
        assert len(groups) == 2
        sizes = sorted(len(g) for g in groups.values())
        assert sizes == [2, 2]

    def test_trailing_layers_without_base_still_grouped(self):
        from unigal.engines.kirikiri.pimg import PimgLayout

        layout = PimgLayout(100, 100, [self._layer("Aa", 10, 10, 0)])
        groups = layout.sets()
        assert len(groups) == 1
        assert len(next(iter(groups.values()))) == 1

    def test_draw_order_is_far_to_near(self):
        from unigal.engines.kirikiri.pimg import PimgLayout

        layout = PimgLayout(
            100, 100,
            [self._layer("Aa", 10, 10, 0), self._layer("Ab", 100, 100, 1)],
        )
        items = next(iter(layout.sets().values()))
        assert [L.depth for L in items] == [1, 0]   # 底图先画

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_layer_chunk_mapping_is_one_to_one(self):
        """层与块必须一一对应，早期用块号换算会撞车导致同一块被贴两次。"""
        from unigal.engines.kirikiri.pimg import decode_layers

        layout = decode_layers(REAL_LAYERED.read_bytes())
        names = [L.chunk_name for L in layout.layers]
        assert len(names) == len(set(names)), f"块被重复使用: {names}"

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_every_group_has_exactly_one_base(self):
        from unigal.engines.kirikiri.pimg import decode_layers

        layout = decode_layers(REAL_LAYERED.read_bytes())
        for name, items in layout.sets().items():
            bases = [
                L for L in items
                if L.width >= layout.width and L.height >= layout.height
            ]
            assert len(bases) == 1, f"{name} 组底图数 {len(bases)}"


class TestCompatInference:
    """字段布局兼容性：不依赖固定的字段位置。"""

    #: ev113_mm 的 6 个层对象真实取值（高,块号,类型,left,层序,透明,top,?,?,宽）
    REAL_OBJS = (
        (440, 7, 6, 862, 0, 255, 474, 13, 1, 545),
        (408, 6, 6, 864, 1, 255, 483, 13, 1, 542),
        (1080, 5, 4, 21, 2, 255, 5, 13, 1, 1920),
        (440, 4, 6, 862, 3, 255, 474, 13, 1, 545),
        (408, 3, 6, 864, 4, 255, 483, 13, 1, 542),
        (1080, 2, 4, 21, 5, 255, 5, 13, 1, 1920),
    )
    DIMS = {(545, 440), (542, 408), (1920, 1080)}

    def test_roles_on_native_layout(self):
        from unigal.engines.kirikiri.pimg import _infer_roles

        roles = _infer_roles(self.REAL_OBJS, self.DIMS, (1920, 1080))
        assert roles == {
            "w": 9, "h": 0, "depth": 4, "alpha": 5, "left": 3, "top": 6,
        }

    @pytest.mark.parametrize("seed", [0, 1, 2, 7])
    def test_roles_survive_permutation(self, seed):
        """字段顺序被打乱后仍应还原出同样的语义——换封装工具时不至于崩。"""
        import random

        from unigal.engines.kirikiri.pimg import _infer_roles

        rnd = random.Random(seed)
        perm = list(range(10))
        rnd.shuffle(perm)
        shuffled = [tuple(o[p] for p in perm) for o in self.REAL_OBJS]

        roles = _infer_roles(shuffled, self.DIMS, (1920, 1080))
        assert roles is not None
        back = {k: perm[v] for k, v in roles.items() if v is not None}
        assert back["w"] == 9 and back["h"] == 0
        assert back["depth"] == 4
        assert back["left"] == 3 and back["top"] == 6

    def test_inference_rejects_inconsistent_data(self):
        from unigal.engines.kirikiri.pimg import _infer_roles

        # 尺寸完全对不上任何块 -> 反推失败，交给固定布局兜底
        assert _infer_roles(self.REAL_OBJS, {(7, 7)}, (1920, 1080)) is None


class TestProbing:
    """几何探测不应解码像素（81 块的样本解码要几十秒）。"""

    def test_probe_does_not_decode(self, monkeypatch):
        from unigal.engines.kirikiri import pimg

        def boom(*a, **k):
            raise AssertionError("探测阶段不应调用解码")

        monkeypatch.setattr(pimg, "decode_tlg", boom)
        if not REAL_LAYERED.exists():
            pytest.skip("缺少分层样本")
        layout = pimg.probe_layers(REAL_LAYERED.read_bytes())
        assert layout is not None
        assert all(L.image is None for L in layout.layers)
        assert all(L.width > 0 and L.height > 0 for L in layout.layers)

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_probe_matches_decode(self):
        from unigal.engines.kirikiri.pimg import decode_layers, probe_layers

        data = REAL_LAYERED.read_bytes()
        a = probe_layers(data)
        b = decode_layers(data)
        assert (a.width, a.height) == (b.width, b.height)
        assert len(a.layers) == len(b.layers)
        for x, y in zip(a.layers, b.layers):
            assert (x.left, x.top, x.width, x.height, x.depth) == (
                y.left, y.top, y.width, y.height, y.depth,
            )

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_decode_fills_images(self):
        from unigal.engines.kirikiri.pimg import decode_layers

        layout = decode_layers(REAL_LAYERED.read_bytes())
        assert all(L.image is not None for L in layout.layers)


class TestCompatInference:
    """字段布局兼容性：不依赖固定的字段位置。"""

    #: ev113_mm 的 6 个层对象真实取值（高,块号,类型,left,层序,透明,top,?,?,宽）
    REAL_OBJS = (
        (440, 7, 6, 862, 0, 255, 474, 13, 1, 545),
        (408, 6, 6, 864, 1, 255, 483, 13, 1, 542),
        (1080, 5, 4, 21, 2, 255, 5, 13, 1, 1920),
        (440, 4, 6, 862, 3, 255, 474, 13, 1, 545),
        (408, 3, 6, 864, 4, 255, 483, 13, 1, 542),
        (1080, 2, 4, 21, 5, 255, 5, 13, 1, 1920),
    )
    DIMS = {(545, 440), (542, 408), (1920, 1080)}

    def test_roles_on_native_layout(self):
        from unigal.engines.kirikiri.pimg import _infer_roles

        roles = _infer_roles(self.REAL_OBJS, self.DIMS, (1920, 1080))
        assert roles == {
            "w": 9, "h": 0, "depth": 4, "alpha": 5, "left": 3, "top": 6,
        }

    @pytest.mark.parametrize("seed", [0, 1, 2, 7])
    def test_roles_survive_permutation(self, seed):
        """字段顺序被打乱后仍应还原出同样的语义——换封装工具时不至于崩。"""
        import random

        from unigal.engines.kirikiri.pimg import _infer_roles

        rnd = random.Random(seed)
        perm = list(range(10))
        rnd.shuffle(perm)
        shuffled = [tuple(o[p] for p in perm) for o in self.REAL_OBJS]

        roles = _infer_roles(shuffled, self.DIMS, (1920, 1080))
        assert roles is not None
        back = {k: perm[v] for k, v in roles.items() if v is not None}
        assert back["w"] == 9 and back["h"] == 0
        assert back["depth"] == 4
        assert back["left"] == 3 and back["top"] == 6

    def test_inference_rejects_inconsistent_data(self):
        from unigal.engines.kirikiri.pimg import _infer_roles

        # 尺寸完全对不上任何块 -> 反推失败，交给固定布局兜底
        assert _infer_roles(self.REAL_OBJS, {(7, 7)}, (1920, 1080)) is None


class TestProbing:
    """几何探测不应解码像素（81 块的样本解码要几十秒）。"""

    def test_probe_does_not_decode(self, monkeypatch):
        from unigal.engines.kirikiri import pimg

        def boom(*a, **k):
            raise AssertionError("探测阶段不应调用解码")

        monkeypatch.setattr(pimg, "decode_tlg", boom)
        if not REAL_LAYERED.exists():
            pytest.skip("缺少分层样本")
        layout = pimg.probe_layers(REAL_LAYERED.read_bytes())
        assert layout is not None
        assert all(L.image is None for L in layout.layers)
        assert all(L.width > 0 and L.height > 0 for L in layout.layers)

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_probe_matches_decode(self):
        from unigal.engines.kirikiri.pimg import decode_layers, probe_layers

        data = REAL_LAYERED.read_bytes()
        a = probe_layers(data)
        b = decode_layers(data)
        assert (a.width, a.height) == (b.width, b.height)
        assert len(a.layers) == len(b.layers)
        for x, y in zip(a.layers, b.layers):
            assert (x.left, x.top, x.width, x.height, x.depth) == (
                y.left, y.top, y.width, y.height, y.depth,
            )

    @pytest.mark.skipif(not REAL_LAYERED.exists(), reason="缺少分层样本")
    def test_decode_fills_images(self):
        from unigal.engines.kirikiri.pimg import decode_layers

        layout = decode_layers(REAL_LAYERED.read_bytes())
        assert all(L.image is not None for L in layout.layers)


class TestJitFallback:
    """加速路径必须与纯 Python 路径逐像素一致。"""

    def test_lzss_jit_matches_python(self):
        from unigal.engines.kirikiri import tlg

        if not tlg._HAS_NUMBA:
            pytest.skip("numba 未安装，只覆盖回退路径")
        if not REAL_LAYERED.exists():
            pytest.skip("缺少分层样本")

        data = REAL_LAYERED.read_bytes()
        index = psb.parse_psb(data)
        payload = bytes(data[index.chunks[0].offset:index.chunks[0].end])

        old = tlg._JIT_FN
        try:
            tlg._JIT_FN = tlg._lzss_decompress_jit
            fast = tlg.decode_tlg(payload)
            tlg._JIT_FN = None
            slow = tlg.decode_tlg(payload)
        finally:
            tlg._JIT_FN = old

        assert (fast.width, fast.height) == (slow.width, slow.height)
        assert fast.pixels == slow.pixels

    def test_fallback_path_works_without_jit(self, monkeypatch):
        from unigal.engines.kirikiri import tlg

        if not REAL_LAYERED.exists():
            pytest.skip("缺少分层样本")

        data = REAL_LAYERED.read_bytes()
        index = psb.parse_psb(data)
        payload = bytes(data[index.chunks[0].offset:index.chunks[0].end])

        expected = tlg.decode_tlg(payload)
        monkeypatch.setattr(tlg, "_JIT_FN", None)
        got = tlg.decode_tlg(payload)
        assert got.pixels == expected.pixels


class TestJitFallback:
    """加速路径必须与纯 Python 路径逐像素一致。"""

    def test_lzss_jit_matches_python(self):
        from unigal.engines.kirikiri import tlg

        if not tlg._HAS_NUMBA:
            pytest.skip("numba 未安装，只覆盖回退路径")
        if not REAL_LAYERED.exists():
            pytest.skip("缺少分层样本")

        data = REAL_LAYERED.read_bytes()
        index = psb.parse_psb(data)
        payload = bytes(data[index.chunks[0].offset:index.chunks[0].end])

        old = tlg._JIT_FN
        try:
            tlg._JIT_FN = tlg._lzss_decompress_jit
            fast = tlg.decode_tlg(payload)
            tlg._JIT_FN = None
            slow = tlg.decode_tlg(payload)
        finally:
            tlg._JIT_FN = old

        assert (fast.width, fast.height) == (slow.width, slow.height)
        assert fast.pixels == slow.pixels

    def test_fallback_path_works_without_jit(self, monkeypatch):
        from unigal.engines.kirikiri import tlg

        if not REAL_LAYERED.exists():
            pytest.skip("缺少分层样本")

        data = REAL_LAYERED.read_bytes()
        index = psb.parse_psb(data)
        payload = bytes(data[index.chunks[0].offset:index.chunks[0].end])

        expected = tlg.decode_tlg(payload)
        monkeypatch.setattr(tlg, "_JIT_FN", None)
        got = tlg.decode_tlg(payload)
        assert got.pixels == expected.pixels
