"""PAC 适配器层测试（PacSignedAdapter）。

底层 ``pac.py`` 的 parse/extract 已有测试，但适配器的
``can_handle`` / ``list_entries`` / ``unpack`` / ``_classify`` 长期零覆盖，
CI 上 pac/__init__.py 只有 30%。这里用合成样本补齐，不依赖真实游戏。
"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from unigal.engines.pac import pac as P
from unigal.engines.pac import PacSignedAdapter, _classify
from unigal.core.models import ResourceKind


def _build_pac(entries: list[tuple[str, bytes]], bad_count: int | None = None) -> bytes:
    """构造合法 PAC：magic + 版本 + 条目数 + 保留区 + 索引 + 数据。"""
    n = len(entries)
    head_len = P.HEADER_SIZE + (n + 1) * P.ENTRY_SIZE
    data = bytearray(head_len)
    data[:4] = P.MAGIC
    struct.pack_into("<I", data, 8, n if bad_count is None else bad_count)

    payload = b""
    for i, (name, content) in enumerate(entries, 1):
        off = P.HEADER_SIZE + i * P.ENTRY_SIZE
        raw = name.encode("shift_jis")
        assert len(raw) <= P.NAME_SIZE
        data[off:off + len(raw)] = raw
        struct.pack_into("<II", data, off + P.NAME_SIZE,
                         head_len + len(payload), len(content))
        payload += content
    return bytes(data) + payload


class TestPacParserErrors:
    """底层 parse_pac 的错误分支与边界。"""

    def test_is_pac_short(self):
        assert P.is_pac(b"PAC ") is False

    def test_is_pac_true(self):
        assert P.is_pac(_build_pac([("a.txt", b"x")])) is True

    def test_is_pac_false_on_garbage(self):
        assert P.is_pac(b"XXXX" + b"\0" * 3000) is False

    def test_parse_wrong_magic(self):
        with pytest.raises(P.PacError, match="不是 PAC"):
            P.parse_pac(b"XXXX" + b"\0" * 3000)

    def test_parse_truncated_header(self):
        with pytest.raises(P.PacError, match="头不完整"):
            P.parse_pac(P.MAGIC + b"\0" * 100)

    def test_parse_zero_entries(self):
        with pytest.raises(P.PacError, match="条目数异常"):
            P.parse_pac(_build_pac([], bad_count=0))

    def test_parse_index_out_of_range(self):
        data = bytearray(P.HEADER_SIZE)
        data[:4] = P.MAGIC
        struct.pack_into("<I", data, 8, 999)  # 索引远超出实际长度
        with pytest.raises(P.PacError, match="索引越界"):
            P.parse_pac(bytes(data))

    def test_parse_entry_data_out_of_range(self):
        # 条目声称数据在文件外
        n = 1
        data = bytearray(P.HEADER_SIZE + (n + 1) * P.ENTRY_SIZE)
        data[:4] = P.MAGIC
        struct.pack_into("<I", data, 8, n)
        off = P.HEADER_SIZE + P.ENTRY_SIZE
        data[off:off + 5] = b"a.txt"
        struct.pack_into("<II", data, off + P.NAME_SIZE, 100000, 100000)
        with pytest.raises(P.PacError, match="越界"):
            P.parse_pac(bytes(data))

    def test_parse_skips_empty_name(self):
        n = 1
        data = bytearray(P.HEADER_SIZE + (n + 1) * P.ENTRY_SIZE)
        data[:4] = P.MAGIC
        struct.pack_into("<I", data, 8, n)
        arc = P.parse_pac(bytes(data))  # 空名条目被跳过
        assert arc.entries == ()

    def test_parse_latin1_fallback(self):
        """非 Shift-JIS 名字回退 latin-1，不抛异常。"""
        n = 1
        data = bytearray(P.HEADER_SIZE + (n + 1) * P.ENTRY_SIZE)
        data[:4] = P.MAGIC
        struct.pack_into("<I", data, 8, n)
        off = P.HEADER_SIZE + P.ENTRY_SIZE
        data[off:off + 4] = b"\xff\xfe\x80\x81"  # 非 UTF-8/Shift-JIS 序列
        struct.pack_into("<II", data, off + P.NAME_SIZE, 0, 0)
        arc = P.parse_pac(bytes(data))
        assert len(arc.entries) == 1
        assert arc.entries[0].name  # 名字非空，未崩溃


class TestClassify:
    @pytest.mark.parametrize("name,kind", [
        ("bgm01.ogg", ResourceKind.AUDIO),
        ("se.WAV", ResourceKind.AUDIO),
        ("voice.mp3", ResourceKind.AUDIO),
        ("cg01.png", ResourceKind.EVENT_CG),
        ("ev.pgd", ResourceKind.EVENT_CG),
        ("photo.JPG", ResourceKind.EVENT_CG),
        ("scene.jpeg", ResourceKind.EVENT_CG),
        ("text.csv", ResourceKind.SCRIPT),
        ("readme.txt", ResourceKind.SCRIPT),
        ("data.xml", ResourceKind.SCRIPT),
        ("mystery.bin", ResourceKind.OTHER),
        ("noext", ResourceKind.OTHER),
    ])
    def test_classify_by_extension(self, name, kind):
        assert _classify(name) is kind


class TestCanHandle:
    def test_valid_pac(self, tmp_path):
        p = tmp_path / "a.pac"
        p.write_bytes(_build_pac([("a.txt", b"x")]))
        assert PacSignedAdapter().can_handle(p)

    def test_wrong_extension(self, tmp_path):
        p = tmp_path / "a.dat"
        p.write_bytes(_build_pac([("a.txt", b"x")]))
        assert not PacSignedAdapter().can_handle(p)

    def test_wrong_magic(self, tmp_path):
        p = tmp_path / "a.pac"
        p.write_bytes(b"XXXX" + b"\0" * 64)
        assert not PacSignedAdapter().can_handle(p)

    def test_too_short(self, tmp_path):
        p = tmp_path / "a.pac"
        p.write_bytes(P.MAGIC + b"\0" * 4)  # 不足 16 字节
        assert not PacSignedAdapter().can_handle(p)

    def test_zero_entries(self, tmp_path):
        p = tmp_path / "a.pac"
        p.write_bytes(_build_pac([], bad_count=0))
        assert not PacSignedAdapter().can_handle(p)

    def test_unreasonable_count(self, tmp_path):
        p = tmp_path / "a.pac"
        p.write_bytes(_build_pac([], bad_count=2_000_000))
        assert not PacSignedAdapter().can_handle(p)

    def test_missing_file(self, tmp_path):
        assert not PacSignedAdapter().can_handle(tmp_path / "nope.pac")


class TestListEntries:
    def test_lists_names_sizes_and_offsets(self, tmp_path):
        p = tmp_path / "a.pac"
        p.write_bytes(_build_pac([("A.TXT", b"hello"), ("B.OGG", b"12345678")]))
        entries = PacSignedAdapter().list_entries(p)
        assert [e.name for e in entries] == ["A.TXT", "B.OGG"]
        assert [e.size for e in entries] == [5, 8]
        assert entries[0].uncompressed_size == 5
        assert entries[0].compressed is False
        assert "offset" in entries[0].metadata


class TestUnpack:
    def test_unpack_writes_files_and_classifies(self, tmp_path):
        src = tmp_path / "in.pac"
        src.write_bytes(_build_pac([
            ("bgm.ogg", b"OGGDATA"),
            ("cg.png", b"PNGDATA"),
            ("script.txt", b"..."),
        ]))
        out = tmp_path / "out"
        result = PacSignedAdapter().unpack(src, out, classify=True)

        assert result.total == 3
        assert result.failed == 0
        kinds = {i.original_name: i.kind for i in result.items}
        assert kinds["bgm.ogg"] is ResourceKind.AUDIO
        assert kinds["cg.png"] is ResourceKind.EVENT_CG
        assert kinds["script.txt"] is ResourceKind.SCRIPT
        for item in result.items:
            assert item.path.exists()
            assert item.path.read_bytes()  # 内容非空

    def test_unpack_without_classify(self, tmp_path):
        src = tmp_path / "in.pac"
        src.write_bytes(_build_pac([("bgm.ogg", b"x")]))
        result = PacSignedAdapter().unpack(src, tmp_path / "out", classify=False)
        assert all(i.kind is ResourceKind.OTHER for i in result.items)

    def test_unpack_filter_skips(self, tmp_path):
        src = tmp_path / "in.pac"
        src.write_bytes(_build_pac([
            ("keep.ogg", b"a"), ("drop.png", b"b"),
        ]))

        class _OnlyOgg:
            def keep(self, name):
                return name.endswith(".ogg")

        result = PacSignedAdapter().unpack(
            src, tmp_path / "out", filters=_OnlyOgg()
        )
        assert result.skipped == 1
        assert [i.original_name for i in result.items] == ["keep.ogg"]

    def test_unpack_progress_reported(self, tmp_path):
        src = tmp_path / "in.pac"
        src.write_bytes(_build_pac([(f"{i}.txt", b"x") for i in range(3)]))
        seen: list[tuple[int, int]] = []
        PacSignedAdapter().unpack(
            src, tmp_path / "out", progress=lambda d, t: seen.append((d, t))
        )
        assert seen == [(1, 3), (2, 3), (3, 3)]

    def test_unpack_counts_failures(self, tmp_path, monkeypatch):
        src = tmp_path / "in.pac"
        src.write_bytes(_build_pac([("bad.txt", b"data")]))

        def _boom(data, entry):
            raise ValueError("模拟提取失败")

        monkeypatch.setattr(P, "extract_entry", _boom)
        result = PacSignedAdapter().unpack(src, tmp_path / "out")
        assert result.failed == 1
        assert result.items == []
        assert any("模拟提取失败" in w for w in result.warnings)
