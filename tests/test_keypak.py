"""Key 社 PAK 归档解析测试。"""

from __future__ import annotations

import struct

import pytest

from unigal import KeyPakAdapter, default_registry
from unigal.engines.keypak import keypak


def _build_pak(entries: list[tuple[str, bytes]], block_size: int = 4) -> bytes:
    # 名字区（NULL 分隔）+ 对齐
    names = b"".join(n.encode("utf-8") + b"\0" for n, _ in entries)
    names_offset = 0x2C + len(entries) * 8  # 紧接索引之后
    idx_size = len(entries) * 8
    data_offset = (names_offset + len(names) + 3) & ~3
    first_block = data_offset // block_size

    head = bytearray(data_offset)
    struct.pack_into("<II", head, 0, data_offset, len(entries))
    struct.pack_into("<I", head, 0x0C, block_size)
    head[0x1C:0x20] = b"\x01\x06\x0a\x08"
    head[0x21] = 2  # 带名字表
    struct.pack_into("<I", head, 0x2C - 4, names_offset)
    struct.pack_into("<I", head, 0x2C, first_block)
    head[names_offset:names_offset + len(names)] = names

    # 条目数据从 data_offset 起按 block_size 对齐存放
    body = bytearray()
    offsets = []
    for _, content in entries:
        offsets.append(data_offset + len(body))
        body += content
        while (data_offset + len(body)) % block_size:
            body += b"\0"
    for i, (_, content) in enumerate(entries):
        struct.pack_into("<II", head, 0x2C + i * 8, offsets[i] // block_size, len(content))
    return bytes(head) + bytes(body)


class TestKeyPak:
    def test_parse_and_extract(self):
        entries = [("a.txt", b"hello"), ("b.bin", b"\x00\x01\x02")]
        arc_bytes = _build_pak(entries)
        assert keypak.is_keypak(arc_bytes)
        arc = keypak.parse_keypak(arc_bytes)
        assert [e.name for e in arc.entries] == ["a.txt", "b.bin"]
        assert keypak.extract(arc_bytes, arc.entries[0]) == b"hello"
        assert keypak.extract(arc_bytes, arc.entries[1]) == b"\x00\x01\x02"

    def test_no_names(self):
        # flags 不含 bit1 时用 00000 / 00001 命名
        data = bytearray(_build_pak([("x", b"abc")]))
        data[0x21] = 0
        arc = keypak.parse_keypak(bytes(data))
        assert arc.entries[0].name == "00000"

    def test_rejects_garbage(self):
        assert not keypak.is_keypak(b"KCAP" + b"\x00" * 100)
        assert not keypak.is_keypak(b"\x00" * 20)


class TestKeyPakAdapter:
    def test_registered(self):
        assert "keypak" in {a.engine_id for a in default_registry().all()}
        assert hasattr(__import__("unigal"), "KeyPakAdapter")

    def test_unpack(self, tmp_path):
        p = tmp_path / "test.PAK"
        p.write_bytes(_build_pak([("sprite.bin", b"PNG DATA")]))
        adapter = KeyPakAdapter()
        assert adapter.can_handle(p)
        out = tmp_path / "out"
        result = adapter.unpack(p, out)
        assert result.failed == 0
        assert len(result.items) == 1
        assert result.items[0].path.read_bytes() == b"PNG DATA"


class TestKeyPakDegradation:
    """适配器在坏输入下必须「降级」而不是抛栈。"""

    def test_can_handle_missing_file(self, tmp_path):
        """路径不存在时返回 False，不能把 OSError 冒到 GUI。"""
        assert KeyPakAdapter().can_handle(tmp_path / "nope.pak") is False

    def test_can_handle_wrong_extension(self, tmp_path):
        p = tmp_path / "a.xp3"
        p.write_bytes(_build_pak([("a.txt", b"x")]))
        assert KeyPakAdapter().can_handle(p) is False

    def test_list_entries(self, tmp_path):
        p = tmp_path / "a.pak"
        p.write_bytes(_build_pak([("a.txt", b"hello"), ("b.txt", b"hi")]))
        entries = KeyPakAdapter().list_entries(p)
        assert [e.name for e in entries] == ["a.txt", "b.txt"]
        assert entries[0].size == 5
        assert entries[0].compressed is False

    def test_list_entries_bad_index(self, tmp_path):
        p = tmp_path / "bad.pak"
        p.write_bytes(b"\x00" * 64)
        with pytest.raises(ValueError, match="Key PAK"):
            KeyPakAdapter().list_entries(p)

    def test_unpack_bad_index_reports_warning(self, tmp_path):
        p = tmp_path / "bad.pak"
        p.write_bytes(b"\x00" * 64)
        result = KeyPakAdapter().unpack(p, tmp_path / "out")
        assert result.total == 0
        assert result.failed == 1
        assert any("索引解析失败" in w for w in result.warnings)

    def test_unpack_unnamed_entry_gets_index_name(self, tmp_path, monkeypatch):
        """条目名为空时用 unnamed_<i> 兜底，否则会写出无名字的文件。"""
        import unigal.engines.keypak as kp_mod
        from types import SimpleNamespace

        p = tmp_path / "a.pak"
        p.write_bytes(b"\x00" * 64)
        arc = SimpleNamespace(
            entries=[SimpleNamespace(name="", size=3),
                     SimpleNamespace(name="ok.txt", size=3)]
        )
        monkeypatch.setattr(kp_mod._keypak, "parse_keypak", lambda data: arc)
        monkeypatch.setattr(kp_mod._keypak, "extract", lambda data, e: b"abc")

        out = tmp_path / "out"
        result = KeyPakAdapter().unpack(p, out)
        assert result.failed == 0
        assert result.items[0].original_name == "unnamed_0"
        assert (out / "unnamed_0").is_file()
        assert (out / "ok.txt").is_file()

    def test_can_handle_ignores_kcap_packages(self, tmp_path):
        """同为 .pak 扩展名时把 KCAP 让给 pak 引擎，避免抢包。"""
        from test_pak import build_pak

        p = tmp_path / "a.pak"
        p.write_bytes(build_pak([("a.tga", b"xx")]))
        assert KeyPakAdapter().can_handle(p) is False

    def test_unpack_with_filter(self, tmp_path):
        from unigal.core.filters import FilterSpec

        p = tmp_path / "a.pak"
        p.write_bytes(_build_pak([("keep.txt", b"1"), ("skip.bin", b"2")]))
        out = tmp_path / "out"
        seen: list[tuple[int, int]] = []
        result = KeyPakAdapter().unpack(
            p, out, filters=FilterSpec(include=["*.txt"]),
            progress=lambda d, t: seen.append((d, t)),
        )
        assert seen == [(1, 2), (2, 2)], "被跳过的条目也要推进进度"
        assert result.total == 1
        assert result.skipped == 1
        assert (out / "keep.txt").is_file()
        assert not (out / "skip.bin").exists()

    def test_unpack_reports_progress(self, tmp_path):
        p = tmp_path / "a.pak"
        p.write_bytes(_build_pak([("a.txt", b"1"), ("b.txt", b"2")]))
        seen: list[tuple[int, int]] = []
        KeyPakAdapter().unpack(
            p, tmp_path / "out", progress=lambda d, t: seen.append((d, t))
        )
        assert seen == [(1, 2), (2, 2)]

    def test_extract_failure_does_not_abort_package(self, tmp_path, monkeypatch):
        """单个条目提取异常只记 warning + failed，其余条目照常落盘。"""
        import unigal.engines.keypak as kp_init

        p = tmp_path / "a.pak"
        p.write_bytes(_build_pak([("a.txt", b"1"), ("b.txt", b"2")]))
        real = kp_init._keypak.extract

        def flaky(data, entry):
            if entry.name == "a.txt":
                raise ValueError("模拟损坏")
            return real(data, entry)

        monkeypatch.setattr(kp_init._keypak, "extract", flaky)
        result = KeyPakAdapter().unpack(p, tmp_path / "out")

        assert result.failed == 1
        assert any("提取失败" in w for w in result.warnings)
        assert (tmp_path / "out" / "b.txt").is_file()


class TestKeyPakCz4Conversion:
    """PAK 里的 CZ 图片要转成可直接打开的 PNG。"""

    def _cz_payload(self) -> bytes:
        from test_cz4 import _cz4_header, _cz4_literal

        # 1x1 / 32bpp：RGB + alpha 共 4 字节，height=1 时不做 delta 滤波
        return _cz4_header(1, 1) + _cz4_literal(b"\x10\x20\x30\x40")

    def test_cz_is_decoded_to_png(self, tmp_path):
        p = tmp_path / "a.pak"
        p.write_bytes(_build_pak([("image", self._cz_payload())]))
        out = tmp_path / "out"
        result = KeyPakAdapter().unpack(p, out)

        assert result.failed == 0
        item = result.items[0]
        assert item.original_name.endswith(".png")
        assert item.compressed is True
        assert item.path.read_bytes().startswith(b"\x89PNG")

    def test_cz_decode_failure_keeps_raw_bytes(self, tmp_path, monkeypatch):
        from unigal.engines.keypak import cz4

        def boom(_data):
            raise cz4.CzError("坏图")

        monkeypatch.setattr(cz4, "decode_cz", boom)
        p = tmp_path / "a.pak"
        p.write_bytes(_build_pak([("image", self._cz_payload())]))
        out = tmp_path / "out"
        result = KeyPakAdapter().unpack(p, out)

        assert any("CZ 图片解码失败" in w for w in result.warnings)
        # 原始数据必须原样保留，不能丢内容
        assert result.items[0].path.read_bytes() == self._cz_payload()
