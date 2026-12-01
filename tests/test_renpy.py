"""Ren'Py RPA 封包解析、适配器与分类测试。"""

from __future__ import annotations

import pickle
import zlib
from pathlib import Path

import pytest

from unigal import default_registry
from unigal.core.models import ResourceKind
from unigal.core.orchestrator import Orchestrator, UnpackerError
from unigal.engines.renpy import rpa
from unigal.engines.renpy.classify import classify


# --------------------------------------------------------------------------
# 构造 RPA 封包
# --------------------------------------------------------------------------
DEFAULT_KEY = 0x1A2B3C4D


def build_rpa(
    files: list[tuple[str, bytes]],
    *,
    version: str = "RPA-3.0",
    key: int = DEFAULT_KEY,
    prefix: bytes = b"",
) -> bytes:
    """按真实布局拼出一个 RPA 文件。

    布局: ``[prefix] header\\n data... index``，索引里保存的偏移是
    **相对文件开头的绝对偏移**（含 prefix 与头部长度）；3.x 会把
    offset/length 与 key 异或。
    """
    blob = bytearray()
    offsets: list[int] = []
    for _name, content in files:
        offsets.append(len(blob))
        blob += content

    use_key = version != "RPA-2.0"
    k = key if use_key else 0

    # 头部长度取决于 index_offset 的位数，先迭代到自洽
    hdr_len = 0
    header = b""
    for _ in range(6):
        index_offset = len(prefix) + hdr_len + len(blob)
        if use_key:
            header = f"{version} {index_offset:08x} {k:08x}\n".encode()
        else:
            header = f"{version} {index_offset:08x}\n".encode()
        if len(header) == hdr_len:
            break
        hdr_len = len(header)

    # 数据区起点 = prefix + 头部
    data_start = len(prefix) + len(header)
    plain = [
        (name, data_start + off, len(content))
        for (name, content), off in zip(files, offsets)
    ]

    if use_key:
        index_items = [(n, o ^ k, ln ^ k) for n, o, ln in plain]
    else:
        index_items = plain
    index_raw = zlib.compress(pickle.dumps(index_items, protocol=2))

    return bytes(prefix) + header + bytes(blob) + index_raw


@pytest.fixture
def rpa_file(tmp_path: Path) -> Path:
    p = tmp_path / "archive.rpa"
    p.write_bytes(
        build_rpa(
            [
                ("script.rpyc", b"RENPY-SCRIPT"),
                ("images/bg/school.png", b"\x89PNG-bg"),
                ("images/cg/cg_01.png", b"\x89PNG-cg"),
                ("audio/voice/e_001.ogg", b"OggS-voice"),
                ("gui/frame.png", b"\x89PNG-ui"),
            ]
        )
    )
    return p


# --------------------------------------------------------------------------
# 格式解析层
# --------------------------------------------------------------------------
class TestRpaFormat:
    def test_header_3_0(self, rpa_file):
        data = rpa_file.read_bytes()
        header = rpa.read_header(data)
        assert header.version == "RPA-3.0"
        assert header.key == DEFAULT_KEY
        assert 0 < header.index_offset < len(data)

    def test_index_entries_restored(self, rpa_file):
        data = rpa_file.read_bytes()
        entries = rpa.parse_index(data, rpa.read_header(data))
        assert [e.name for e in entries][0] == "script.rpyc"
        assert len(entries) == 5
        for e in entries:
            assert e.offset >= 0 and e.length >= 0
            assert e.offset + e.length <= len(data)

    def test_extract_content(self, rpa_file):
        data = rpa_file.read_bytes()
        entries = rpa.parse_index(data, rpa.read_header(data))
        by_name = {e.name: e for e in entries}
        assert rpa.extract_entry(data, by_name["audio/voice/e_001.ogg"]) == b"OggS-voice"

    def test_rpa_2_0_without_key(self, tmp_path):
        p = tmp_path / "old.rpa"
        p.write_bytes(build_rpa([("a.txt", b"hello")], version="RPA-2.0"))
        data = p.read_bytes()
        header = rpa.read_header(data)
        assert header.version == "RPA-2.0"
        assert header.key == 0
        entries = rpa.parse_index(data, header)
        assert rpa.extract_entry(data, entries[0]) == b"hello"

    def test_rpa_3_2_with_prefix(self, tmp_path):
        p = tmp_path / "prefixed.rpa"
        p.write_bytes(
            build_rpa(
                [("x.bin", b"payload")],
                version="RPA-3.2",
                prefix=b"# fake header for obfuscation\n" + b"\x00" * 20,
            )
        )
        data = p.read_bytes()
        header = rpa.read_header(data)
        assert header.version == "RPA-3.2"
        assert header.header_start > 0
        entries = rpa.parse_index(data, header)
        assert rpa.extract_entry(data, entries[0]) == b"payload"

    def test_binary_content_preserved(self):
        payload = bytes(range(256)) * 4
        data = build_rpa([("bin/blob.dat", payload)])
        header = rpa.read_header(data)
        entries = rpa.parse_index(data, header)
        assert rpa.extract_entry(data, entries[0]) == payload

    def test_not_rpa(self):
        # 含有 "RPA-" 字样但后面没有版本号的普通文件不应被误判
        assert rpa.is_rpa(b"NOT-AN-RPA-FILE" * 10) is False
        with pytest.raises(ValueError):
            rpa.read_header(b"\x00" * 64)

    def test_index_offset_out_of_range(self):
        bad = b"RPA-3.0 ffffffff 00000001\n" + b"\x00" * 32
        header = rpa.read_header(bad)
        with pytest.raises(ValueError, match="越界"):
            rpa.parse_index(bad, header)

    def test_malformed_header(self):
        with pytest.raises(ValueError):
            rpa.read_header(b"RPA-3.0 nothex 1234\n")


class TestPickleSafety:
    """索引是 pickle，必须阻断代码执行。"""

    def _wrap_evil(self, payload_obj) -> bytes:
        index_raw = zlib.compress(pickle.dumps(payload_obj, protocol=2))
        header = f"RPA-3.0 {0:08x} 00000000\n".encode()
        # index_offset 指向索引开头
        offset = len(header)
        header = f"RPA-3.0 {offset:08x} 00000000\n".encode()
        return header + index_raw

    def test_os_system_payload_rejected(self):
        class Evil:
            def __reduce__(self):
                import os

                return (os.system, ("echo pwned",))

        data = self._wrap_evil([("a.txt", 0, 4), Evil()])
        with pytest.raises(ValueError, match="反序列化"):
            rpa.parse_index(data, rpa.read_header(data))

    def test_class_with_global_reference_rejected(self):
        # 引用任意模块里的可调用对象都应被白名单挡住
        data = self._wrap_evil([__import__("pathlib").Path("/tmp/x")])
        with pytest.raises(ValueError):
            rpa.parse_index(data, rpa.read_header(data))

    def test_plain_data_still_allowed(self):
        # 白名单不能误伤正常索引
        data = self._wrap_evil([("a.txt", 0, 4)])
        entries = rpa.parse_index(data, rpa.read_header(data))
        assert entries[0].name == "a.txt"


# --------------------------------------------------------------------------
# 适配器
# --------------------------------------------------------------------------
class TestRenPyAdapter:
    def test_can_handle(self, rpa_file, tmp_path):
        adapter = default_registry().get("renpy")
        assert adapter.can_handle(rpa_file)

        fake = tmp_path / "fake.rpa"
        fake.write_bytes(b"this is not an rpa archive at all")
        assert not adapter.can_handle(fake)

    def test_detect_via_registry(self, rpa_file):
        adapter = default_registry().detect(rpa_file)
        assert adapter.engine_id == "renpy"

    def test_unpack(self, rpa_file, tmp_path):
        orch = Orchestrator(default_registry())
        out = tmp_path / "out"
        result = orch.unpack(rpa_file, out)

        assert result.engine_name == "Ren'Py"
        assert result.total == 5
        assert (out / "script.rpyc").read_bytes() == b"RENPY-SCRIPT"
        assert (out / "images" / "bg" / "school.png").read_bytes() == b"\x89PNG-bg"

    def test_list_entries(self, rpa_file):
        orch = Orchestrator(default_registry())
        entries = orch.list_entries(rpa_file)
        assert len(entries) == 5
        by_name = {e.name: e for e in entries}
        assert by_name["audio/voice/e_001.ogg"].uncompressed_size == len(b"OggS-voice")
        assert by_name["script.rpyc"].metadata["rpa_version"] == "RPA-3.0"

    def test_selective_extraction(self, rpa_file, tmp_path):
        orch = Orchestrator(default_registry())
        out = tmp_path / "only"
        result = orch.unpack(rpa_file, out, include=["*.png"])
        assert result.total == 3
        assert result.skipped == 2
        assert not (out / "script.rpyc").exists()

    def test_traversal_defended(self, tmp_path):
        evil = tmp_path / "evil.rpa"
        evil.write_bytes(build_rpa([("../../escaped.txt", b"boom")]))

        orch = Orchestrator(default_registry())
        out = tmp_path / "sandbox"
        orch.unpack(evil, out)

        root = out.resolve()
        for f in out.rglob("*"):
            if f.is_file():
                assert root in f.resolve().parents
        assert not (tmp_path / "escaped.txt").exists()

    def test_report(self, rpa_file, tmp_path):
        import json

        from unigal.core.orchestrator import REPORT_FILENAME

        orch = Orchestrator(default_registry())
        out = tmp_path / "rep"
        orch.unpack(rpa_file, out, report=True)
        data = json.loads((out / REPORT_FILENAME).read_text(encoding="utf-8"))
        assert data["engine"] == "Ren'Py"
        assert data["total"] == 5

    def test_broken_index_yields_warning(self, tmp_path):
        bad = tmp_path / "broken.rpa"
        bad.write_bytes(b"RPA-3.0 00000020 00000000\n" + b"\x00" * 16)

        orch = Orchestrator(default_registry())
        result = orch.unpack(bad, tmp_path / "out")
        assert result.total == 0
        assert result.warnings


# --------------------------------------------------------------------------
# 分类
# --------------------------------------------------------------------------
class TestRenPyClassify:
    @pytest.mark.parametrize(
        "path,expected",
        [
            ("script.rpyc", ResourceKind.SCRIPT),
            ("tl/chinese/script.rpyc", ResourceKind.SCRIPT),
            ("images/bg/school.png", ResourceKind.BACKGROUND),
            ("images/cg/cg_01.png", ResourceKind.EVENT_CG),
            ("images/characters/eileen.png", ResourceKind.CHARACTER),
            ("audio/voice/e_001.ogg", ResourceKind.AUDIO),
            ("music/theme.opus", ResourceKind.AUDIO),
            ("movies/op.webm", ResourceKind.VIDEO),
            ("gui/frame.png", ResourceKind.SYSTEM_UI),
            ("fonts/DejaVuSans.ttf", ResourceKind.SYSTEM_UI),
            ("images/misc/unknown.png", ResourceKind.MISC),
            ("saves/1-1-LT1.save", ResourceKind.SYSTEM_UI),
            ("weird.xyz", ResourceKind.OTHER),
        ],
    )
    def test_classify(self, path, expected):
        assert classify(path) == expected

    def test_names_with_spaces(self):
        # Ren'Py 常见带空格的图片名
        assert classify("images/bg room day.png") == ResourceKind.MISC
        assert classify("images/cg/cg 01.png") == ResourceKind.EVENT_CG
