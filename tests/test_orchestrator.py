"""编排器与命令行接口的测试。

覆盖：
- 引擎识别与强制指定
- 解包报告（单归档 / 批量）
- 归档内恶意路径不逃逸输出目录
- CLI 子命令的端到端行为
"""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

import pytest

from unigal import default_registry
from unigal.cli.main import main
from unigal.core.orchestrator import (
    REPORT_FILENAME,
    Orchestrator,
    UnknownEngineError,
)
from unigal.engines.kirikiri import xp3


# --------------------------------------------------------------------------
# 构造最小的未加密 XP3
# --------------------------------------------------------------------------
def _chunk(magic: bytes, data: bytes) -> bytes:
    return magic + struct.pack("<Q", len(data)) + data


def _utf16le(s: str) -> bytes:
    return s.encode("utf-16-le") + b"\x00\x00"


def build_xp3(
    files: list[tuple[str, bytes]], *, compress_index: bool = True
) -> bytes:
    """构造真实布局的 XP3。

    布局::

        magic(11) + u64 索引偏移
        文件数据...
        索引包装: u8 flag + u64 长度 [+ u64 原长] + chunk 流
        File chunk 内部再嵌 info / segm / adlr / time

    早期版本写的是「magic(8) + 索引大小 + 平铺索引」，那套格式真实封包里不存在，
    测试等于在自证一个错误的假设。
    """
    data = bytearray()
    rel = []
    for _name, content in files:
        rel.append(len(data))
        data += content

    def chunk(magic: bytes, body: bytes) -> bytes:
        return magic + struct.pack("<Q", len(body)) + body

    index = bytearray()
    for (name, content), off in zip(files, rel):
        nb = _utf16le(name)
        info = struct.pack("<I", 0)                      # flags
        info += struct.pack("<Q", len(content))          # 原始大小
        info += struct.pack("<Q", len(content))          # 存储大小
        info += struct.pack("<H", len(name))             # 字符数（真实封包如此）
        info += nb

        body = chunk(xp3.CHUNK_INFO, info)
        segm = struct.pack("<I", 0)                      # 未压缩
        segm += struct.pack("<Q", xp3.HEADER_SIZE + off)
        segm += struct.pack("<Q", len(content))
        segm += struct.pack("<Q", len(content))
        body += chunk(xp3.CHUNK_SEGM, segm)
        body += chunk(
            xp3.CHUNK_ADLR, struct.pack("<I", zlib.adler32(content) & 0xFFFFFFFF)
        )
        body += chunk(xp3.CHUNK_TIME, struct.pack("<Q", 0))
        index += chunk(xp3.CHUNK_FILE, body)

    index_offset = xp3.HEADER_SIZE + len(data)
    if compress_index:
        comp = zlib.compress(bytes(index))
        wrapper = (
            b"\x01"
            + struct.pack("<Q", len(comp))
            + struct.pack("<Q", len(index))
            + comp
        )
    else:
        wrapper = b"\x00" + struct.pack("<Q", len(index)) + bytes(index)

    return (
        xp3.MAGIC + struct.pack("<Q", index_offset) + bytes(data) + wrapper
    )


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    p = tmp_path / "data.xp3"
    p.write_bytes(
        build_xp3(
            [
                ("scenario/first.ks", b"*start"),
                ("bgimage/bg01.tlg", b"not-a-real-tlg"),
                ("voice/v001.ogg", b"OggS"),
            ]
        )
    )
    return p


# --------------------------------------------------------------------------
# Orchestrator
# --------------------------------------------------------------------------
class TestOrchestrator:
    def test_unpack_creates_files(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        out = tmp_path / "out"
        result = orch.unpack(archive, out)

        assert result.engine_name == "Kirikiri"
        assert result.total == 3
        assert (out / "scenario" / "first.ks").read_bytes() == b"*start"
        assert (out / "voice" / "v001.ogg").read_bytes() == b"OggS"

    def test_force_engine_by_id(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        result = orch.unpack(archive, tmp_path / "out", engine="kirikiri")
        assert result.engine_name == "Kirikiri"

    def test_unknown_engine_id_raises(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        with pytest.raises(UnknownEngineError):
            orch.unpack(archive, tmp_path / "out", engine="nope")

    def test_unrecognized_file_raises(self, tmp_path):
        p = tmp_path / "mystery.bin"
        p.write_bytes(b"\x00" * 32)
        orch = Orchestrator(default_registry())
        with pytest.raises(UnknownEngineError):
            orch.unpack(p, tmp_path / "out")

    def test_report_written(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        out = tmp_path / "out"
        orch.unpack(archive, out, report=True)

        report = json.loads((out / REPORT_FILENAME).read_text(encoding="utf-8"))
        assert report["engine"] == "Kirikiri"
        assert report["total"] == 3
        assert sum(report["counts"].values()) == 3

    def test_no_report_by_default(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        out = tmp_path / "out"
        orch.unpack(archive, out)
        assert not (out / REPORT_FILENAME).exists()

    def test_batch_report(self, tmp_path):
        a1 = tmp_path / "a.xp3"
        a2 = tmp_path / "b.xp3"
        a1.write_bytes(build_xp3([("x.ks", b"1")]))
        a2.write_bytes(build_xp3([("y.ks", b"2")]))

        orch = Orchestrator(default_registry())
        base = tmp_path / "unpacked"
        results = orch.unpack_many([a1, a2], base, report=True)

        assert len(results) == 2
        assert all(r.total == 1 for r in results)
        assert (base / "a" / "x.ks").exists()
        assert (base / "b" / "y.ks").exists()

        agg = json.loads((base / REPORT_FILENAME).read_text(encoding="utf-8"))
        assert agg["archives"] == 2
        assert agg["total_files"] == 2

    def test_batch_continues_after_failure(self, tmp_path):
        good = tmp_path / "good.xp3"
        good.write_bytes(build_xp3([("x.ks", b"1")]))
        bad = tmp_path / "bad.bin"
        bad.write_bytes(b"\x00" * 16)

        orch = Orchestrator(default_registry())
        results = orch.unpack_many([good, bad], tmp_path / "out")

        assert len(results) == 2
        assert results[0].total == 1
        assert results[1].warnings  # 失败的记录保留下来

    def test_progress_callback(self, archive, tmp_path):
        seen: list[tuple[int, int]] = []
        orch = Orchestrator(default_registry())
        orch.unpack(archive, tmp_path / "out", progress=lambda d, t: seen.append((d, t)))
        assert seen[-1] == (3, 3)


class TestListEntries:
    def test_lists_without_extracting(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        entries = orch.list_entries(archive)

        assert len(entries) == 3
        names = [e.name for e in entries]
        assert "scenario/first.ks" in names
        assert entries[0].extension == "ks"
        # 没有产生任何输出文件
        assert not list(tmp_path.rglob("*_unpacked*"))

    def test_entry_sizes(self, archive):
        orch = Orchestrator(default_registry())
        by_name = {e.name: e for e in orch.list_entries(archive)}
        assert by_name["bgimage/bg01.tlg"].uncompressed_size == len(b"not-a-real-tlg")
        assert by_name["bgimage/bg01.tlg"].metadata["segments"] == 1

    def test_forced_engine(self, archive):
        orch = Orchestrator(default_registry())
        assert len(orch.list_entries(archive, engine="kirikiri")) == 3

    def test_unknown_engine_raises(self, archive):
        orch = Orchestrator(default_registry())
        with pytest.raises(UnknownEngineError):
            orch.list_entries(archive, engine="nope")

    def test_unrecognized_file_raises(self, tmp_path):
        junk = tmp_path / "junk.bin"
        junk.write_bytes(b"\x00" * 16)
        orch = Orchestrator(default_registry())
        with pytest.raises(UnknownEngineError):
            orch.list_entries(junk)

    def test_missing_file_raises(self, tmp_path):
        from unigal.core.orchestrator import UnpackerError

        orch = Orchestrator(default_registry())
        with pytest.raises(UnpackerError):
            orch.list_entries(tmp_path / "nope.xp3")

    def test_cli_list(self, archive, capsys):
        assert main(["list", str(archive)]) == 0
        out = capsys.readouterr().out
        assert "scenario/first.ks" in out
        assert "共 3 个文件" in out

    def test_cli_list_json(self, archive, capsys):
        assert main(["list", str(archive), "--json"]) == 0
        rows = json.loads(capsys.readouterr().out)
        assert len(rows) == 3
        assert rows[0]["extension"] == "ks"

    def test_cli_list_grep(self, archive, capsys):
        assert main(["list", str(archive), "--grep", "IMAGE"]) == 0
        out = capsys.readouterr().out
        assert "bg01.tlg" in out
        assert "first.ks" not in out
        assert "共 1 个文件" in out

    def test_cli_list_limit(self, archive, capsys):
        assert main(["list", str(archive), "--limit", "1"]) == 0
        out = capsys.readouterr().out
        assert "还有 2 条未显示" in out

    def test_cli_list_bad_file(self, tmp_path):
        junk = tmp_path / "junk.bin"
        junk.write_bytes(b"\x00" * 16)
        assert main(["list", str(junk)]) == 1

    def test_cli_list_key_file_missing(self, archive, tmp_path):
        assert (
            main(["list", str(archive), "--key-file", str(tmp_path / "nope.bin")]) == 2
        )


class TestCapabilities:
    def test_both_engines_declare_selective_extraction(self):
        from unigal.core.models import Capability

        for adapter in default_registry().all():
            assert adapter.supports(Capability.SELECTIVE_EXTRACTION), adapter.engine_id
            assert adapter.supports_encryption() is adapter.supports(
                Capability.ENCRYPTION
            )

    def test_only_kirikiri_declares_encryption(self):
        from unigal.core.models import Capability

        by_id = {a.engine_id: a for a in default_registry().all()}
        assert by_id["kirikiri"].supports(Capability.ENCRYPTION)
        assert not by_id["yu-ris"].supports(Capability.ENCRYPTION)
        # 未声明加密的引擎不应向用户索取密钥
        assert by_id["yu-ris"].required_key() is False


class TestSelectiveExtraction:
    def test_include_only_extracts_matching(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        out = tmp_path / "sel"
        result = orch.unpack(archive, out, include=["*.tlg"])

        assert result.total == 1
        assert result.skipped == 2
        assert (out / "bgimage" / "bg01.tlg").exists()
        assert not (out / "scenario").exists()

    def test_exclude_skips_matching(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        out = tmp_path / "sel"
        result = orch.unpack(archive, out, exclude=["voice"])

        assert result.total == 2
        assert result.skipped == 1
        assert not (out / "voice").exists()

    def test_no_filter_skips_nothing(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        result = orch.unpack(archive, tmp_path / "all")
        assert result.skipped == 0

    def test_report_records_skipped(self, archive, tmp_path):
        orch = Orchestrator(default_registry())
        out = tmp_path / "rep"
        orch.unpack(archive, out, include=["*.ks"], report=True)
        report = json.loads((out / REPORT_FILENAME).read_text(encoding="utf-8"))
        assert report["skipped"] == 2
        assert report["total"] == 1

    def test_list_entries_filtered(self, archive):
        orch = Orchestrator(default_registry())
        entries = orch.list_entries(archive, include=["*.ks"])
        assert [e.name for e in entries] == ["scenario/first.ks"]

    def test_cli_only(self, archive, tmp_path, capsys):
        out = tmp_path / "cli-only"
        assert main(["unpack", str(archive), "-o", str(out), "--only", "*.ogg"]) == 0
        stdout = capsys.readouterr().out
        assert "文件数: 1" in stdout
        assert "已跳过: 2" in stdout

    def test_cli_list_only(self, archive, capsys):
        assert main(["list", str(archive), "--only", "*.tlg"]) == 0
        out = capsys.readouterr().out
        assert "bg01.tlg" in out
        assert "first.ks" not in out


class TestPathTraversalDefense:
    def test_malicious_names_stay_inside_output(self, tmp_path):
        evil = tmp_path / "evil.xp3"
        evil.write_bytes(
            build_xp3(
                [
                    ("../../pwned.txt", b"escaped"),
                    ("..\\..\\pwned2.txt", b"escaped"),
                    ("/abs/pwned3.txt", b"escaped"),
                ]
            )
        )

        orch = Orchestrator(default_registry())
        out = tmp_path / "sandbox"
        orch.unpack(evil, out)

        root = out.resolve()
        extracted = [p for p in out.rglob("*") if p.is_file()]
        assert extracted
        for p in extracted:
            assert root in p.resolve().parents

        # 确认没有写在 out 的上一级
        assert not (tmp_path / "pwned.txt").exists()
        assert not (tmp_path / "pwned2.txt").exists()


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
class TestCli:
    def test_list_engines(self, capsys):
        assert main(["list-engines"]) == 0
        out = capsys.readouterr().out
        assert "YU-RIS" in out
        assert "Kirikiri" in out
        assert "encryption" in out
        assert "selective_extraction" in out

    def test_unpack_command(self, archive, tmp_path, capsys):
        out = tmp_path / "cli-out"
        assert main(["unpack", str(archive), "-o", str(out)]) == 0
        stdout = capsys.readouterr().out
        assert "Kirikiri" in stdout
        assert "文件数: 3" in stdout
        assert (out / "scenario" / "first.ks").exists()

    def test_unpack_json(self, archive, tmp_path, capsys):
        out = tmp_path / "cli-json"
        assert main(["unpack", str(archive), "-o", str(out), "--json"]) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["engine"] == "Kirikiri"
        assert payload[0]["total"] == 3

    def test_unpack_report(self, archive, tmp_path):
        out = tmp_path / "cli-report"
        assert main(["unpack", str(archive), "-o", str(out), "--report"]) == 0
        assert (out / REPORT_FILENAME).exists()

    def test_unpack_missing_file_returns_error(self, tmp_path):
        assert main(["unpack", str(tmp_path / "nope.xp3")]) == 1

    def test_detect_command(self, archive, capsys):
        assert main(["detect", str(archive)]) == 0
        assert "Kirikiri" in capsys.readouterr().out

    def test_detect_directory(self, archive, tmp_path, capsys):
        (tmp_path / "junk.bin").write_bytes(b"\x00" * 8)
        assert main(["detect", str(tmp_path)]) == 0
        out = capsys.readouterr().out
        assert "识别 1 个" in out

    def test_detect_recurses_into_subdirs(self, tmp_path, capsys):
        sub = tmp_path / "game" / "pac"
        sub.mkdir(parents=True)
        (sub / "data.xp3").write_bytes(build_xp3([("a.ks", b"1")]))

        assert main(["detect", str(tmp_path)]) == 0
        out = capsys.readouterr().out
        assert "Kirikiri" in out
        assert "识别 1 个" in out

    def test_detect_depth_limit(self, tmp_path, capsys):
        deep = tmp_path / "a" / "b" / "c" / "d"
        deep.mkdir(parents=True)
        (deep / "data.xp3").write_bytes(build_xp3([("a.ks", b"1")]))

        assert main(["detect", str(tmp_path), "--depth", "1"]) == 0
        assert "识别 0 个" in capsys.readouterr().out

        assert main(["detect", str(tmp_path), "--depth", "5"]) == 0
        assert "识别 1 个" in capsys.readouterr().out

    def test_detect_flags_misleading_extension(self, tmp_path, capsys):
        # 后缀是 .xp3 但内容是 MPEG/可执行文件之类的假货
        fake = tmp_path / "oops.xp3"
        fake.write_bytes(b"\x00\x00\x01\xba" + b"\x00" * 32)

        assert main(["detect", str(tmp_path)]) == 0
        out = capsys.readouterr().out
        assert "后缀像 Kirikiri" in out
        assert "文件头不符" in out

    def test_detect_json_includes_hint(self, tmp_path, capsys):
        fake = tmp_path / "oops.ypf"
        fake.write_bytes(b"MZ" + b"\x00" * 32)

        assert main(["detect", str(tmp_path), "--json"]) == 0
        rows = json.loads(capsys.readouterr().out)
        assert rows[0]["engine"] is None
        assert "YU-RIS" in rows[0]["mismatch_hint"]

    def test_detect_json(self, archive, capsys):
        assert main(["detect", str(archive), "--json"]) == 0
        rows = json.loads(capsys.readouterr().out)
        assert rows[0]["engine_id"] == "kirikiri"

    def test_key_file_loading(self, tmp_path, capsys):
        key = tmp_path / "ecb.bin"
        key.write_bytes(b"\x01\x00\x00\x00" * 1024)

        from unigal.cli.main import load_key_file

        ecb = load_key_file(str(key))
        assert len(ecb) == 1024
        assert ecb[0] == 1
