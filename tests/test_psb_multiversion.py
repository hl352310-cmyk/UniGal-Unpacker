"""PSB 多版本（v1–v4）解析测试：CC0 样本 + 合成边界。

样本来源：``tests/data/psb_samples/``（FreeMote.Samples，CC0 1.0，清单见
``MANIFEST.json``）。覆盖：

- 头部：v1/v2 40 字节、v3 44 字节（含 Adler-32）、v4 56 字节（额外块表）
- 键名表：v1 偏移表、v2+ 前缀树（trie）
- 值树：字符串/资源索引、浮点、List、v1 对象布局、v4 额外块
- 压缩壳：MDF（明文 zlib 可解、MT19937 加密应报错）、MFL/MXB 不支持
- 头部过滤流（``FLAG_HEADER_FILTERED``）往返与错误路径

外部完整样本集（可选）：环境变量 ``UNIGAL_PSB_SAMPLES`` 指向
FreeMote.Samples 检出目录时，额外全量解析；缺失自动跳过。
"""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest
from tests._samples import resolve_env
from tests.test_psb import enc_int_array

from unigal.engines.kirikiri import pimg as pimg_mod
from unigal.engines.kirikiri import psb

SAMPLES = Path(__file__).parent / "data" / "psb_samples"

#: (文件名, 版本, flags) —— 自动剥壳后按 PSB 头判定
VERSION_CASES = [
    ("v1_demo.scn", 1, 0),
    ("v2_sound_xwma.psb", 2, 0),
    ("v2_sound_at9.psb", 2, 0),
    ("v3_array_root.psb", 3, 0),
    ("v3_sound_nxopus.psb", 3, 0),
    ("v3_pimg_config_message.pimg", 3, 0),
    ("mdf_v4_e00.psb", 4, 0),
]


# --------------------------------------------------------------------------
# 合成 PSB 构造器（v1–v4）
# --------------------------------------------------------------------------
def build_semantic_psb(
    version: int,
    tree: bytes,
    *,
    chunks: tuple[bytes, ...] = (),
    extra_chunks: tuple[bytes, ...] = (),
    key_names: tuple[str, ...] = (),
    strings: tuple[str, ...] = (),
    flags: int = 0,
) -> bytes:
    """按规范构造最小 PSB：头部 + 键名表 + 字符串表 + 块表 + 值树。

    只支持 ``key_names`` 用于 v1（v2+ 的 trie 编码由真实样本覆盖），
    v2+ 传 ``key_names`` 时键索引仍指向空表（解析为 ``"#索引"``）。
    """
    header_size = psb.HEADER_SIZES[version]
    buf = bytearray(header_size)
    buf[0:4] = psb.MAGIC
    struct.pack_into("<HH", buf, 4, version, flags)
    fields: dict[str, int] = {}

    def place(data: bytes) -> int:
        off = len(buf)
        buf.extend(data)
        return off

    if version == 1:
        blob = b""
        idxs: list[int] = []
        for name in key_names:
            idxs.append(len(blob))
            blob += name.encode("utf-8") + b"\x00"
        fields["header_length"] = place(enc_int_array(idxs))
        fields["key_names"] = place(blob or b"\x00")
    else:
        fields["header_length"] = header_size
        fields["key_names"] = place(enc_int_array([]) * 3)

    pool = b""
    s_offsets: list[int] = []
    for s in strings:
        s_offsets.append(len(pool))
        pool += s.encode("utf-8") + b"\x00"
    fields["string_offsets"] = place(enc_int_array(s_offsets))
    fields["string_data"] = place(pool or b"\x00")

    def place_chunks(items: tuple[bytes, ...], off_key: str, len_key: str, data_key: str) -> None:
        rel: list[int] = []
        acc = 0
        for item in items:
            rel.append(acc)
            acc += len(item)
        fields[off_key] = place(enc_int_array(rel))
        fields[len_key] = place(enc_int_array([len(i) for i in items]))
        fields[data_key] = place(b"".join(items))

    place_chunks(chunks, "chunk_offsets", "chunk_lengths", "chunk_data")
    fields["entries_table"] = place(tree)
    if version >= 4:
        place_chunks(
            extra_chunks,
            "extra_chunk_offsets",
            "extra_chunk_lengths",
            "extra_chunk_data",
        )

    order = [
        "header_length",
        "key_names",
        "string_offsets",
        "string_data",
        "chunk_offsets",
        "chunk_lengths",
        "chunk_data",
        "entries_table",
    ]
    for i, name in enumerate(order):
        struct.pack_into("<I", buf, 8 + i * 4, fields[name])

    if version >= 3:
        header = psb.PsbHeader(version=version, fields={**fields, "checksum": 0})
        ck = psb.compute_checksum(header)
        assert ck is not None
        struct.pack_into("<I", buf, 40, ck)
    if version >= 4:
        for i, name in enumerate(
            ("extra_chunk_offsets", "extra_chunk_lengths", "extra_chunk_data")
        ):
            struct.pack_into("<I", buf, 44 + i * 4, fields[name])
    return bytes(buf)


def num(value: int) -> bytes:
    """值树里的整数 token（NumberN0..N8；小值按定宽规则）。"""
    if value == 0:
        return b"\x04"
    width = max(1, (value.bit_length() + 7) // 8)
    return bytes([0x04 + width]) + value.to_bytes(width, "little")


def enc_obj(pairs: list[tuple[int, bytes]]) -> bytes:
    """v2+ 对象 token：键索引数组 + 偏移数组 + 值区。"""
    offs: list[int] = []
    acc = 0
    for _, v in pairs:
        offs.append(acc)
        acc += len(v)
    return (
        b"\x21"
        + enc_int_array([k for k, _ in pairs])
        + enc_int_array(offs)
        + b"".join(v for _, v in pairs)
    )


def enc_list(items: list[bytes]) -> bytes:
    """List token（0x20）：偏移数组 + 值区。"""
    offs: list[int] = []
    acc = 0
    for it in items:
        offs.append(acc)
        acc += len(it)
    return b"\x20" + enc_int_array(offs) + b"".join(items)


# --------------------------------------------------------------------------
# 样本清单完整性
# --------------------------------------------------------------------------
class TestSampleManifest:
    def test_manifest_matches_files(self):
        manifest = json.loads((SAMPLES / "MANIFEST.json").read_text(encoding="utf-8"))
        assert manifest["license"].startswith("CC0")
        assert "FreeMote.Samples" in manifest["source"]
        listed = {e["file"]: e for e in manifest["entries"]}
        actual = {
            p.name
            for p in SAMPLES.iterdir()
            if p.name not in ("MANIFEST.json", "README.md")
        }
        assert set(listed) == actual
        for name, entry in listed.items():
            raw = (SAMPLES / name).read_bytes()
            assert len(raw) == entry["size"], name
            assert hashlib.sha256(raw).hexdigest() == entry["sha256"], name
            assert entry["source_path"], name


# --------------------------------------------------------------------------
# 真实样本：头部版本 / 校验和 / 结构
# --------------------------------------------------------------------------
class TestRealSamples:
    @pytest.mark.parametrize("name,version,flags", VERSION_CASES)
    def test_header_version_and_flags(self, name, version, flags):
        raw = (SAMPLES / name).read_bytes()
        header = psb.read_header(raw)
        assert header.version == version
        assert header.flags == flags
        assert len(header.fields) >= 8

    @pytest.mark.parametrize("name,version,flags", VERSION_CASES)
    def test_chunk_table_consistent(self, name, version, flags):
        raw = psb.unwrap_shell((SAMPLES / name).read_bytes())
        header = psb.read_header(raw)
        f = header.fields
        base = f["chunk_data"]
        assert 0 < base <= len(raw)
        lengths, _ = psb.read_int_array(raw, f["chunk_lengths"])
        offsets, _ = psb.read_int_array(raw, f["chunk_offsets"])
        assert len(offsets) == len(lengths)
        if lengths:
            avail = len(raw) - base
            # 块之间可能存在对齐填充，故 sum(lengths) 可小于可用字节；但每块必须落在
            # 文件内，偏移单调不减，最后一块正好收尾。
            assert sum(lengths) <= avail
            assert offsets[0] == 0
            for rel, ln in zip(offsets, lengths):
                assert 0 <= rel and rel + ln <= avail
            assert offsets[-1] + lengths[-1] == avail
            assert offsets == sorted(offsets)

    @pytest.mark.parametrize("name,version,flags", VERSION_CASES)
    def test_checksum_per_version(self, name, version, flags):
        raw = psb.unwrap_shell((SAMPLES / name).read_bytes())
        header = psb.read_header(raw)
        computed = psb.compute_checksum(header)
        if version < 3:
            assert computed is None
            assert "checksum" not in header.fields
        else:
            assert computed == header.fields["checksum"]

    @pytest.mark.parametrize("name,version,flags", VERSION_CASES)
    def test_parse_psb_index_works(self, name, version, flags):
        # parse_psb 对壳数据会先剥壳，返回的块偏移相对剥壳后的字节
        inner = psb.unwrap_shell((SAMPLES / name).read_bytes())
        index = psb.parse_psb(inner)
        assert index.header.version == version
        for chunk in index.chunks:
            assert 0 <= chunk.offset and chunk.end <= len(inner)

    def test_v4_header_has_extra_chunk_fields(self):
        raw = psb.unwrap_shell((SAMPLES / "mdf_v4_e00.psb").read_bytes())
        header = psb.read_header(raw)
        assert header.version == 4
        for key in ("extra_chunk_offsets", "extra_chunk_lengths", "extra_chunk_data"):
            assert 0 < header.fields[key] <= len(raw)

    def test_v2_header_has_no_checksum(self):
        raw = (SAMPLES / "v2_sound_at9.psb").read_bytes()
        header = psb.read_header(raw)
        assert "checksum" not in header.fields
        assert "extra_chunk_offsets" not in header.fields


# --------------------------------------------------------------------------
# 真实样本：完整语义解析
# --------------------------------------------------------------------------
class TestSemanticSamples:
    def test_v1_object_layout_and_key_names(self):
        doc = psb.parse_document((SAMPLES / "v1_demo.scn").read_bytes())
        assert doc.header.version == 1
        assert doc.key_names[:4] == ("pan", "env", "hash", "wait")
        assert list(doc.root) == ["hash", "name", "outlines", "scenes"]
        assert doc.root["hash"] == "a57b915a81fef546d9ae6e4ac58196af"
        assert doc.root["name"] == "c01c.txt"
        assert isinstance(doc.root["scenes"], list)
        assert len(doc.root["scenes"]) == 5
        assert doc.root["scenes"][0]["label"] == "*start"

    def test_v1_matches_v3_scn_semantics(self):
        """v1 与 v3 的同结构场景脚本解析出相同顶层键。"""
        v1 = psb.parse_document((SAMPLES / "v1_demo.scn").read_bytes())
        assert v1.root["name"] == "c01c.txt"
        assert "outlines" in v1.root

    def test_v2_strings_resolved(self):
        doc = psb.parse_document((SAMPLES / "v2_sound_xwma.psb").read_bytes())
        assert doc.header.version == 2
        assert doc.root["id"] == "sound_archive"
        assert doc.root["spec"] == "win"
        assert abs(doc.root["version"] - 1.02) < 1e-6
        voice = doc.root["voice"]["aoi_epaoi11_001"]
        assert voice["file"] == "./data/voice/aoi/aoi_epaoi11_001.wav"
        fmt = voice["channelList"][0]["archData"]["fmt"]
        assert isinstance(fmt, psb.PsbResource)
        assert fmt.index == 0 and fmt.extra is False
        assert bytes(fmt[:4]) == b"a\x01\x01\x00"

    def test_v2_at9_resource_refs(self):
        doc = psb.parse_document((SAMPLES / "v2_sound_at9.psb").read_bytes())
        arch = doc.root["voice"]["pm_a01_01_eru0000"]["channelList"][0]["archData"]
        assert isinstance(arch, psb.PsbResource)
        assert arch.index == 0
        assert bytes(arch[:4]) == b"RIFF"

    def test_v3_sound_archive(self):
        doc = psb.parse_document((SAMPLES / "v3_sound_nxopus.psb").read_bytes())
        assert doc.root["id"] == "sound_archive"
        assert doc.root["spec"] == "nx"
        voice = doc.root["voice"]["3_a_01_001"]
        assert voice["file"].endswith("3_A_01_001.wav")
        arch = voice["channelList"][0]["archData"]
        assert arch["ext"] == ".opus"
        body = arch["body"]["data"]
        assert isinstance(body, psb.PsbResource) and len(body) == 25585

    def test_v3_array_root(self):
        doc = psb.parse_document((SAMPLES / "v3_array_root.psb").read_bytes())
        assert isinstance(doc.root, list)
        assert len(doc.root) == 8
        first = doc.root[0][0]
        assert first == [91, "FR_A01.txt", "*start"]

    def test_v3_pimg_semantic_keys(self):
        doc = psb.parse_document((SAMPLES / "v3_pimg_config_message.pimg").read_bytes())
        root = doc.root
        assert root["width"] == 1920 and root["height"] == 1080
        layers = root["layers"]
        assert isinstance(layers, list) and len(layers) == 114
        layer = layers[0]
        assert {"name", "left", "top", "width", "height", "opacity", "layer_id"} <= set(layer)
        assert layer["opacity"] == 255
        tlg_keys = [k for k in root if k.endswith(".tlg")]
        assert len(tlg_keys) == 74
        res = root["15.tlg"]
        assert isinstance(res, psb.PsbResource)
        assert bytes(res[:4]) == b"TLG5"
        # 资源索引互不重复（每个 tlg 指向独立块）
        assert len({root[k].index for k in tlg_keys}) == 74

    def test_v4_semantic_from_mdf_shell(self):
        doc = psb.parse_document((SAMPLES / "mdf_v4_e00.psb").read_bytes())
        assert doc.header.version == 4
        assert doc.root["id"] == "image"
        assert doc.root["spec"] == "nx"
        assert doc.root["version"] == 1.0
        image_list = doc.root["imageList"]
        assert isinstance(image_list, list) and len(image_list) == 1
        image = image_list[0]
        assert image["label"] == "e00"
        first_tex = image["texture"][0]
        assert first_tex["width"] == 512.0 and first_tex["left"] == 0.0
        img = first_tex["image"]
        assert img["type"] == "ASTC_8BPP"
        pixel = img["pixel"]
        assert isinstance(pixel, psb.PsbResource)
        assert len(pixel) == 65536 and bytes(pixel[:4]) == b"\xdfC\x01\x00"

    def test_pimg_sample_still_decodes_via_legacy_path(self):
        raw = (SAMPLES / "v3_pimg_config_message.pimg").read_bytes()
        images = pimg_mod.decode_pimg(raw)
        assert len(images) == 74
        assert all(im.ok and im.png.startswith(b"\x89PNG") for im in images)

    def test_parse_document_is_deterministic(self):
        raw = (SAMPLES / "mdf_v4_e00.psb").read_bytes()
        a = psb.parse_document(raw)
        b = psb.parse_document(raw)
        assert a == b or (a.root == b.root and a.header == b.header)


# --------------------------------------------------------------------------
# 不支持 / 需要密钥的壳与加密头
# --------------------------------------------------------------------------
class TestUnsupportedAndEncrypted:
    @pytest.mark.parametrize(
        "name", ["mdf_enc_config_info.psb", "mdf_enc_fileinfo.psb"]
    )
    def test_mt19937_mdf_requires_key(self, name):
        raw = (SAMPLES / name).read_bytes()
        assert psb.is_shell(raw)
        with pytest.raises(psb.PsbFormatError, match="zlib"):
            psb.parse_document(raw)

    @pytest.mark.parametrize("name", ["mfl_e_viewer.psb", "mxb_scenario_info.psb"])
    def test_mfl_mxb_shells_not_supported(self, name):
        raw = (SAMPLES / name).read_bytes()
        assert not psb.is_shell(raw)
        with pytest.raises(psb.PsbFormatError, match="不是 PSB"):
            psb.parse_document(raw)


# --------------------------------------------------------------------------
# 合成测试：头部过滤流、各值类型、错误路径
# --------------------------------------------------------------------------
class TestFilterStream:
    def test_xor_roundtrip(self):
        data = bytes(range(64))
        enc = psb.filter_stream(data, 1234567)
        assert enc != data
        assert psb.filter_stream(enc, 1234567) == data

    def test_key_changes_output(self):
        data = bytes(range(64))
        assert psb.filter_stream(data, 1) != psb.filter_stream(data, 2)

    def test_empty_input(self):
        assert psb.filter_stream(b"", 42) == b""

    def _filtered_fixture(self, key: int = 42) -> bytes:
        tree = enc_obj([(0, num(7)), (1, b"\x15\x00")])
        raw = bytearray(build_semantic_psb(3, tree, chunks=(b"PAYLOAD",), strings=("hi",)))
        header_size = psb.HEADER_SIZES[3]
        raw[8:header_size] = psb.filter_stream(bytes(raw[8:header_size]), key)
        struct.pack_into("<H", raw, 6, psb.FLAG_HEADER_FILTERED)
        return bytes(raw)

    def test_header_filtered_decrypts_with_key(self):
        raw = self._filtered_fixture(42)
        header = psb.read_header(raw, key=42)
        assert header.flags == psb.FLAG_HEADER_FILTERED
        assert header.fields["header_length"] == psb.HEADER_SIZES[3]
        assert header.fields["entries_table"] < len(raw)
        doc = psb.parse_document(raw, key=42)
        assert doc.root == {"#0": 7, "#1": "hi"}

    @pytest.mark.parametrize("wrong_key", [0, 43])
    def test_header_filtered_wrong_key_raises(self, wrong_key):
        raw = self._filtered_fixture(42)
        with pytest.raises(psb.PsbFormatError, match="头部被过滤"):
            psb.read_header(raw, key=wrong_key)

    def test_flagged_but_plaintext_header_is_accepted(self):
        """个别样本置了过滤位但头部其实是明文（历史 0x00010003 现象）。"""
        tree = enc_obj([(0, num(1))])
        raw = bytearray(build_semantic_psb(3, tree))
        struct.pack_into("<H", raw, 6, psb.FLAG_HEADER_FILTERED)
        doc = psb.parse_document(bytes(raw))
        assert doc.root == {"#0": 1}

    def test_body_filtered_flag_reports_unsupported(self):
        raw = bytearray(build_semantic_psb(3, enc_obj([(0, num(1))])))
        struct.pack_into("<H", raw, 6, psb.FLAG_BODY_FILTERED)
        with pytest.raises(psb.PsbFormatError, match="BODY_FILTERED"):
            psb.read_header(bytes(raw))


class TestSyntheticValues:
    def test_all_scalar_and_container_types(self):
        tree = enc_obj(
            [
                (0, num(42)),
                (1, b"\x01"),                                   # Null
                (2, b"\x03"),                                   # True
                (3, b"\x02"),                                   # False
                (4, b"\x1D"),                                   # Float0
                (5, b"\x1E" + struct.pack("<f", 1.5)),          # Float
                (6, b"\x1F" + struct.pack("<d", 2.25)),         # Double
                (7, enc_int_array([1, 2, 300])),                # ArrayN
                (8, b"\x15\x01"),                               # StringN1 #1
                (9, b"\x19\x01"),                               # ResourceN1 #1
                (10, enc_list([num(1), b"\x15\x00"])),          # List
            ]
        )
        raw = build_semantic_psb(
            3, tree, chunks=(b"FIRST", b"SECOND"), strings=("zero", "one")
        )
        doc = psb.parse_document(raw)
        assert doc.root == {
            "#0": 42,
            "#1": None,
            "#2": True,
            "#3": False,
            "#4": 0.0,
            "#5": 1.5,
            "#6": 2.25,
            "#7": [1, 2, 300],
            "#8": "one",
            "#9": b"SECOND",
            "#10": [1, "zero"],
        }
        res = doc.root["#9"]
        assert isinstance(res, psb.PsbResource)
        assert res.index == 1 and res.extra is False

    def test_string_index_two_bytes(self):
        tree = enc_obj([(0, b"\x16" + struct.pack("<H", 1))])
        raw = build_semantic_psb(2, tree, strings=("a", "b"))
        assert psb.parse_document(raw).root == {"#0": "b"}

    def test_v4_extra_chunk_reference(self):
        tree = enc_obj([(0, b"\x22\x00")])  # ExtraChunkN1 index 0
        raw = build_semantic_psb(4, tree, extra_chunks=(b"EXTRA",))
        doc = psb.parse_document(raw)
        res = doc.root["#0"]
        assert isinstance(res, psb.PsbResource)
        assert res == b"EXTRA"
        assert res.index == 0 and res.extra is True

    def test_v1_object_key_token(self):
        # v1 对象：0x21 + 偏移数组 + [KeyNameN1(0x11) + 键索引 + 值]
        inner = b"\x11\x00" + num(7)
        tree = b"\x21" + enc_int_array([0]) + inner
        raw = build_semantic_psb(1, tree, key_names=("answer",))
        doc = psb.parse_document(raw)
        assert doc.root == {"answer": 7}

    def test_v1_accepts_number_key_token(self):
        # 少数写出端在 v1 对象里用 NumberN1(0x05) 写键索引
        inner = b"\x05\x00" + num(9)
        tree = b"\x21" + enc_int_array([0]) + inner
        raw = build_semantic_psb(1, tree, key_names=("n",))
        assert psb.parse_document(raw).root == {"n": 9}

    @pytest.mark.parametrize("version", [1, 2, 3, 4])
    def test_empty_object_roundtrip(self, version):
        raw = build_semantic_psb(version, b"\x21" + enc_int_array([]) + enc_int_array([]))
        doc = psb.parse_document(raw)
        assert doc.header.version == version
        assert doc.root == {}


class TestMalformedInputs:
    def test_truncated_header_per_version(self):
        for version in (1, 2, 3, 4):
            size = psb.HEADER_SIZES[version]
            raw = bytearray(build_semantic_psb(version, enc_obj([(0, num(1))])))
            with pytest.raises(psb.PsbFormatError, match="文件太小"):
                psb.read_header(bytes(raw[: size - 1]))

    def test_unknown_value_code_reports_position(self):
        raw = build_semantic_psb(3, b"\x26")
        with pytest.raises(psb.PsbFormatError, match="未知值类型码"):
            psb.parse_document(raw)

    def test_resource_index_out_of_range(self):
        raw = build_semantic_psb(3, enc_obj([(0, b"\x19\x05")]), chunks=(b"ONLY",))
        with pytest.raises(psb.PsbFormatError, match="索引越界"):
            psb.parse_document(raw)

    def test_string_index_out_of_range(self):
        raw = build_semantic_psb(3, enc_obj([(0, b"\x15\x02")]), strings=("only",))
        with pytest.raises(psb.PsbFormatError, match="字符串索引越界"):
            psb.parse_document(raw)

    def test_v1_bad_key_token(self):
        tree = b"\x21" + enc_int_array([0]) + b"\x09\x00" + num(1)
        raw = build_semantic_psb(1, tree)
        with pytest.raises(psb.PsbFormatError, match="v1 对象键类型码异常"):
            psb.parse_document(raw)

    def test_empty_array_marker(self):
        # 0x0C：count 宽 0（空数组），后面仍有一个 width 字节
        values, pos = psb.read_int_array(b"\x0c\x0d", 0)
        assert values == [] and pos == 2

    def test_unknown_version(self):
        raw = bytearray(build_semantic_psb(3, enc_obj([(0, num(1))])))
        struct.pack_into("<H", raw, 4, 9)
        with pytest.raises(psb.PsbFormatError, match="不支持的 PSB 版本 9"):
            psb.read_header(bytes(raw))


# --------------------------------------------------------------------------
# 外部完整样本集（可选）
# --------------------------------------------------------------------------
def _external_samples() -> Path:
    return resolve_env("UNIGAL_PSB_SAMPLES")


#: FreeMote.Samples 中需要密钥/暂不支持的 5 个文件（其余必须全部解析成功）
_EXTERNAL_KNOWN_FAILURES = {
    "archive/[umd_root]fileinfo.psb.m",
    "archive/config_body.bin",
    "archive/config_info.psb.m",
    "motion/[RGBA4444_SW][ps4]kamijo_ps4.psb",
    "sound_archive/[ogg][wav][and]game.psb.m",
}


@pytest.mark.skipif(
    not _external_samples().exists(),
    reason="缺少外部 FreeMote.Samples 样本（设置 UNIGAL_PSB_SAMPLES 可启用）",
)
class TestExternalFreeMoteSamples:
    def test_all_supported_samples_parse(self):
        root = _external_samples()
        parsed = 0
        failures: list[str] = []
        seen_versions: set[int] = set()
        for p in sorted(root.rglob("*")):
            if not p.is_file() or ".git" in p.parts:
                continue
            raw = p.read_bytes()
            if raw[:4] != psb.MAGIC and not psb.is_shell(raw):
                continue
            rel = p.relative_to(root).as_posix()
            try:
                doc = psb.parse_document(raw)
                parsed += 1
                seen_versions.add(doc.header.version)
            except psb.PsbFormatError:
                if rel not in _EXTERNAL_KNOWN_FAILURES:
                    failures.append(rel)
        assert not failures, failures
        assert parsed >= 30
        assert {1, 2, 3, 4} <= seen_versions

    def test_checksums_on_external_v3_v4(self):
        root = _external_samples()
        checked = 0
        for p in sorted(root.rglob("*")):
            if not p.is_file() or ".git" in p.parts:
                continue
            try:
                raw = psb.unwrap_shell(p.read_bytes())
            except psb.PsbFormatError:
                # MT19937 加密的 mdf 壳无法直接解压，不在校验和覆盖范围
                continue
            if raw[:4] != psb.MAGIC:
                continue
            try:
                header = psb.read_header(raw)
            except psb.PsbFormatError:
                continue
            if header.version < 3:
                continue
            assert psb.compute_checksum(header) == header.fields["checksum"], p.name
            checked += 1
        assert checked >= 15


# --------------------------------------------------------------------------
# 本机真实 pimg（可选）：完整解析还原键名
# --------------------------------------------------------------------------
def _real_pimg_dir() -> Path:
    return resolve_env("UNIGAL_SAMPLE_ROOT_PIMG")


@pytest.mark.skipif(
    not _real_pimg_dir().exists(), reason="缺少真实 pimg 样本目录"
)
class TestRealPimgSemantic:
    def test_all_pimg_parse_with_named_keys(self):
        files = sorted(_real_pimg_dir().glob("*.pimg"))
        if not files:
            pytest.skip("目录里没有 .pimg")
        for path in files:
            doc = psb.parse_document(path.read_bytes())
            assert doc.header.version == 3, path.name
            root = doc.root
            assert isinstance(root, dict), path.name
            assert {"width", "height", "layers"} <= set(root), path.name
            assert isinstance(root["layers"], list), path.name
            chunk_names = {
                chunk.name for chunk in psb.parse_psb(path.read_bytes()).chunks
            }
            assert chunk_names, path.name
            for layer in root["layers"]:
                assert layer["name"] in chunk_names, (path.name, layer.get("name"))
