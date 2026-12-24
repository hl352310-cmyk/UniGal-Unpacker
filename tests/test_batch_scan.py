"""扫描 / 压缩包 / 批量分类的输出测试（合成样本，无版权素材依赖）。"""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest

from tests._samples import sample_root

from unigal import default_registry
from unigal.core.batch import scan_unpack
from unigal.core.container import extract_container, is_container
from unigal.core.scanner import scan_archives


def _build_ovk(entries: list[tuple[int, bytes]]) -> bytes:
    n = len(entries)
    off = 4 + n * 16
    idx = b""
    data = b""
    for sid, payload in entries:
        idx += struct.pack("<IIII", len(payload), off + len(data), sid, 0)
        data += payload
    return struct.pack("<I", n) + idx + data


@pytest.fixture
def game_dir(tmp_path: Path) -> Path:
    g = tmp_path / "game"
    g.mkdir()
    (g / "voice").mkdir()
    (g / "voice" / "v0001.ovk").write_bytes(
        _build_ovk([(1, b"OggS" + b"\0" * 12), (2, b"OggS" + b"\0" * 20)])
    )
    (g / "readme.txt").write_text("not an archive")
    (g / "fake.xp3").write_bytes(b"not xp3")
    return g


class TestScanner:
    def test_finds_by_magic_not_extension(self, game_dir):
        found = scan_archives(game_dir, default_registry())
        assert [p.name for p in found] == ["v0001.ovk"]

    def test_skips_output_dir(self, tmp_path, game_dir):
        out = game_dir / "v0001_unpacked"
        out.mkdir()
        (out / "nested.ovk").write_bytes(
            _build_ovk([(9, b"OggS" + b"\0" * 8)])
        )
        found = scan_archives(game_dir, default_registry())
        assert all("unpacked" not in p.parts for p in found)

    def test_non_recursive(self, game_dir):
        found = scan_archives(game_dir, default_registry(), recursive=False)
        assert found == []


class TestContainer:
    def test_zip_extract(self, tmp_path, game_dir):
        z = tmp_path / "game.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.write(game_dir / "voice" / "v0001.ovk", "voice/v0001.ovk")
        assert is_container(z)
        with extract_container(z) as d:
            assert d is not None
            found = scan_archives(d, default_registry())
            assert [p.name for p in found] == ["v0001.ovk"]

    def test_plain_dir_passthrough(self, game_dir):
        with extract_container(game_dir) as d:
            assert d == game_dir

    def test_zip_slip_rejected(self, tmp_path):
        z = tmp_path / "evil.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("../../escape.txt", "bad")
        with extract_container(z) as d:
            assert not (d.parent / "escape.txt").exists()


class TestBatchUnpack:
    def test_organized_output(self, game_dir, tmp_path):
        rep = scan_unpack(game_dir, tmp_path / "out", default_registry())
        assert rep.archives_found == 1
        assert len(rep.results) == 1
        pkg = tmp_path / "out" / "v0001"
        assert (pkg / "audio").is_dir()
        assert len(list((pkg / "audio").iterdir())) == 2
        assert (tmp_path / "out" / "unigal-scan-report.json").is_file()

    def test_flat_output(self, game_dir, tmp_path):
        rep = scan_unpack(
            game_dir, tmp_path / "out", default_registry(),
            organize_by_kind=False,
        )
        pkg = tmp_path / "out" / "v0001"
        assert not (pkg / "audio").exists()
        assert len(list(pkg.glob("*.ogg"))) == 2
        assert rep.organized is False

    def test_progress_called(self, game_dir, tmp_path):
        seen = []
        scan_unpack(
            game_dir, tmp_path / "out", default_registry(),
            progress=lambda done, total, name: seen.append((done, total, name)),
        )
        # 进度放大 1000 倍以容纳包内细分：每包结束时为 i*1000/N*1000
        assert all(total == 1000 for _, total, _ in seen)
        assert seen[-1] == (1000, 1000, "v0001.ovk")

    def test_progress_granularity_per_entry(self, tmp_path):
        """回归：批量进度必须细分到包内条目，不能每封包才回调一次。

        Bug 背景：解 474MB 的 fgimage.xp3 时进度长时间停在 50%，
        用户误以为卡死——因为原来只在封包结束时回调一次。
        这个测试用合成 OVK（多条目）在 CI 上复现同样的不变量，
        不依赖任何真实游戏样本。
        """
        game = tmp_path / "game"
        game.mkdir()
        # 单封包、20 个条目
        entries = [(i, b"OggS" + bytes([i]) * 16) for i in range(20)]
        (game / "many.ovk").write_bytes(_build_ovk(entries))

        seen: list[tuple[int, int]] = []
        scan_unpack(
            game, tmp_path / "out", default_registry(),
            progress=lambda done, total, _name: seen.append((done, total)),
        )

        # 修复前：只有 1 次回调 (1000, 1000)
        # 修复后：每个条目都推进进度，至少 20 次
        assert len(seen) >= 20, (
            f"进度回调太少：{len(seen)} 次，20 个条目——可能退回每包一次"
        )
        # 进度必须单调递增
        fracs = [d / t for d, t in seen if t > 0]
        assert fracs == sorted(fracs), "进度出现回退"
        # 中间过程必须覆盖多个不同的百分比，而不是 0% 直接跳 100%
        mid = [f for f in fracs if 0 < f < 1]
        assert len(set(mid)) >= 5, (
            f"进度缺少中间态：{sorted(set(mid))[:10]}"
        )


class TestDecompressFastPath:
    """numba 快速路径与纯 Python 必须逐字节一致。"""

    def test_jit_matches_pure_python(self):
        """JIT 与纯 Python 路径逐字节一致（用真实回退流，跨过 64KB 阈值）。"""
        import unigal.engines.g00.g00 as G

        expected = 70000
        # 每 8 个字面量前放一个 flag 字节 0xFF
        literal = bytes(range(256))
        src = bytearray()
        while len(src) < expected + expected // 8 + 1:
            src.append(0xFF)          # 8 个 token 全是字面量
            src += literal[:8]
        src = bytes(src)

        saved_njit = G._njit
        G._njit = None
        G._LZSS_JIT = None
        try:
            pure = G._decompress(src, expected)
        finally:
            G._njit = saved_njit
            G._LZSS_JIT = None
        if saved_njit is None:
            pytest.skip("numba 未安装")

        fast = G._decompress(src, expected)
        assert fast == pure


class TestPacFormat:
    def test_parse_and_extract(self, tmp_path):
        import struct
        from unigal.engines.pac import pac as P

        n = 2
        data = bytearray(P.HEADER_SIZE + (n + 1) * P.ENTRY_SIZE)
        data[:4] = P.MAGIC
        struct.pack_into("<I", data, 8, n)
        # 第 0 条伪条目留空；第 1/2 条指向数据
        payload_start = P.HEADER_SIZE + (n + 1) * P.ENTRY_SIZE
        p1 = b"hello"
        p2 = b"world!"
        for i, (name, payload, pos) in enumerate(
            [("A.TXT", p1, payload_start), ("B.TXT", p2, payload_start + len(p1))], 1
        ):
            off = P.HEADER_SIZE + i * P.ENTRY_SIZE
            data[off:off + len(name)] = name.encode("shift_jis")
            struct.pack_into("<II", data, off + P.NAME_SIZE, pos, len(payload))
        data += p1 + p2

        arc = P.parse_pac(bytes(data))
        assert [e.name for e in arc.entries] == ["A.TXT", "B.TXT"]
        assert P.extract_entry(data, arc.entries[0]) == b"hello"
        assert P.extract_entry(data, arc.entries[1]) == b"world!"


class TestOrganize:
    def test_grouping_lossless_and_bounded(self):
        from unigal.core.organize import plan_groups

        names = [f"__sys_cf_{i:04d}" for i in range(500)]
        names += [f"bg_{i:04d}" for i in range(50)]
        names += ["lonely"]
        groups = plan_groups(names, threshold=100)
        flat = [n for v in groups.values() for n in v]
        assert sorted(flat) == sorted(names)
        assert all(len(v) <= 100 for v in groups.values())
        assert not any(len(v) == 1 for v in groups.values())

    def test_prefix_key(self):
        from unigal.core.organize import prefix_key

        assert prefix_key("__sys_bk_bg00.g00", 3) == "sys_bk"
        assert prefix_key("BG501a.g00", 3) == "BG501a"

    def test_duplicate_names_preserved(self):
        from unigal.core.organize import plan_groups

        groups = plan_groups(["same", "same", "other"], threshold=10)
        flat = [n for v in groups.values() for n in v]
        assert flat.count("same") == 2


class TestOrganize:
    def test_grouping_lossless_and_bounded(self):
        from unigal.core.organize import plan_groups

        names = [f"__sys_cf_{i:04d}" for i in range(500)]
        names += [f"bg_{i:04d}" for i in range(50)]
        names += ["lonely"]
        groups = plan_groups(names, threshold=100)
        flat = [n for v in groups.values() for n in v]
        assert sorted(flat) == sorted(names)
        assert all(len(v) <= 100 for v in groups.values())
        assert not any(len(v) == 1 for v in groups.values())

    def test_prefix_key(self):
        from unigal.core.organize import prefix_key

        assert prefix_key("__sys_bk_bg00.g00", 3) == "sys_bk"
        assert prefix_key("BG501a.g00", 3) == "BG501a"

    def test_duplicate_names_preserved(self):
        from unigal.core.organize import plan_groups

        groups = plan_groups(["same", "same", "other"], threshold=10)
        flat = [n for v in groups.values() for n in v]
        assert flat.count("same") == 2


class TestRarBackend:
    def test_bsdtar_detected_on_windows(self):
        import sys as _sys
        from unigal.core.container import _find_bsdtar, rar_backend_available

        if _sys.platform != "win32":
            pytest.skip("Windows only")
        tool = _find_bsdtar()
        assert tool is not None
        assert "system32" in tool.lower()  # 不能用 Git Bash 的 tar
        assert rar_backend_available() is True

    def test_rar_extract_if_sample_exists(self):
        import sys as _sys
        from pathlib import Path
        from unigal.core.container import extract_container, rar_backend_available

        if _sys.platform != "win32" or not rar_backend_available():
            pytest.skip("no RAR backend")
        p = sample_root("") / "(無修正ゲーム) 千恋万花 中国語版/fontfix.rar"
        if not p.exists():
            pytest.skip("no local sample")
        with extract_container(p) as d:
            files = [f.stat().st_size for f in Path(d).iterdir()]
        assert files and files[0] > 0


class TestRarBackend:
    def test_bsdtar_detected_on_windows(self):
        import sys as _sys
        from unigal.core.container import _find_bsdtar, rar_backend_available

        if _sys.platform != "win32":
            pytest.skip("Windows only")
        tool = _find_bsdtar()
        assert tool is not None
        assert "system32" in tool.lower()  # 不能用 Git Bash 的 tar
        assert rar_backend_available() is True

    def test_rar_extract_if_sample_exists(self):
        import sys as _sys
        from pathlib import Path
        from unigal.core.container import extract_container, rar_backend_available

        if _sys.platform != "win32" or not rar_backend_available():
            pytest.skip("no RAR backend")
        p = sample_root("") / "(無修正ゲーム) 千恋万花 中国語版/fontfix.rar"
        if not p.exists():
            pytest.skip("no local sample")
        with extract_container(p) as d:
            files = [f.stat().st_size for f in Path(d).iterdir()]
        assert files and files[0] > 0


class TestContainerMagic:
    def test_zip_without_extension_detected(self, tmp_path):
        import zipfile
        from unigal.core.container import detect_container_format, is_container

        p = tmp_path / "noext"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("a.txt", "x")
        assert detect_container_format(p) == "zip"
        assert is_container(p) is True

    def test_fake_extension_rejected(self, tmp_path):
        from unigal.core.container import detect_container_format

        p = tmp_path / "fake.zip"
        p.write_bytes(b"this is not a zip")
        assert detect_container_format(p) is None

    def test_rar_magic(self, tmp_path):
        from unigal.core.container import detect_container_format

        p = tmp_path / "a.rar"
        p.write_bytes(b"Rar!\x1a\x07\x00" + b"\0" * 16)
        assert detect_container_format(p) == "rar"

    def test_7z_magic(self, tmp_path):
        from unigal.core.container import detect_container_format

        p = tmp_path / "a.7z"
        p.write_bytes(b"7z\xbc\xaf\x27\x1c" + b"\0" * 16)
        assert detect_container_format(p) == "7z"

    def test_zip_with_wrong_ext_extracts(self, tmp_path):
        import zipfile
        from unigal.core.container import extract_container

        p = tmp_path / "game.bin"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("a.txt", "hello")
        with extract_container(p) as d:
            assert (Path(d) / "a.txt").read_text() == "hello"


class TestContainerErrors:
    """压缩包的异常路径——不依赖本机样本，CI 必须覆盖。"""

    def test_nonexistent_path_returns_none(self, tmp_path):
        from unigal.core.container import detect_container_format, is_container

        p = tmp_path / "missing.zip"
        assert detect_container_format(p) is None
        assert is_container(p) is True  # 扩展名兜底

    def test_bogus_extension_gets_clear_error(self, tmp_path):
        import pytest
        from unigal.core.container import ContainerError, extract_container

        p = tmp_path / "bad.zip"
        p.write_bytes(b"not a real archive at all")
        with pytest.raises(ContainerError, match="格式不符"):
            with extract_container(p):
                pass

    def test_plain_file_passthrough(self, tmp_path):
        from unigal.core.container import extract_container

        p = tmp_path / "readme.txt"
        p.write_text("hello")
        with extract_container(p) as d:
            assert d == p

    def test_size_limit_zip(self, tmp_path):
        import pytest
        import zipfile
        from unigal.core.container import ContainerError, extract_container

        p = tmp_path / "big.zip"
        with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_STORED) as z:
            z.writestr("x.bin", b"a" * 10000)
        with pytest.raises(ContainerError, match="上限"):
            with extract_container(p, max_total_size=100):
                pass

    def test_zip_slip_from_absolute_path(self, tmp_path):
        import zipfile
        from unigal.core.container import extract_container

        p = tmp_path / "abs.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("/etc/evil.txt", "bad")
            z.writestr("ok.txt", "good")
        with extract_container(p) as d:
            # 绝对路径成员被改写成 base 内的安全路径，绝不能写到系统目录
            assert not Path("/etc/evil.txt").exists()
            assert (Path(d) / "ok.txt").is_file()
            assert (Path(d) / "etc" / "evil.txt").is_file()


class TestOrganizeEdgeCases:
    def test_empty_input(self):
        from unigal.core.organize import plan_groups

        assert plan_groups([]) == {}

    def test_all_names_collapse_to_misc(self):
        from unigal.core.organize import plan_groups

        groups = plan_groups(["a", "b", "c"], threshold=2)
        flat = [n for v in groups.values() for n in v]
        assert sorted(flat) == ["a", "b", "c"]

    def test_index_bucketing_when_fragmented(self):
        from unigal.core.organize import plan_groups

        # 前缀各不同但都超阈值 -> 应触发序号分桶兜底
        names = [f"u{i}_" + "x" * 20 for i in range(50)]
        groups = plan_groups(names, threshold=10, min_group_size=100)
        flat = [n for v in groups.values() for n in v]
        assert len(flat) == len(names)


class TestContainerErrors:
    """压缩包的异常路径——不依赖本机样本，CI 必须覆盖。"""

    def test_nonexistent_path_returns_none(self, tmp_path):
        from unigal.core.container import detect_container_format, is_container

        p = tmp_path / "missing.zip"
        assert detect_container_format(p) is None
        assert is_container(p) is True  # 扩展名兜底

    def test_bogus_extension_gets_clear_error(self, tmp_path):
        import pytest
        from unigal.core.container import ContainerError, extract_container

        p = tmp_path / "bad.zip"
        p.write_bytes(b"not a real archive at all")
        with pytest.raises(ContainerError, match="格式不符"):
            with extract_container(p):
                pass

    def test_plain_file_passthrough(self, tmp_path):
        from unigal.core.container import extract_container

        p = tmp_path / "readme.txt"
        p.write_text("hello")
        with extract_container(p) as d:
            assert d == p

    def test_size_limit_zip(self, tmp_path):
        import pytest
        import zipfile
        from unigal.core.container import ContainerError, extract_container

        p = tmp_path / "big.zip"
        with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_STORED) as z:
            z.writestr("x.bin", b"a" * 10000)
        with pytest.raises(ContainerError, match="上限"):
            with extract_container(p, max_total_size=100):
                pass

    def test_zip_slip_from_absolute_path(self, tmp_path):
        import zipfile
        from unigal.core.container import extract_container

        p = tmp_path / "abs.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("/etc/evil.txt", "bad")
            z.writestr("ok.txt", "good")
        with extract_container(p) as d:
            # 绝对路径成员被改写成 base 内的安全路径，绝不能写到系统目录
            assert not Path("/etc/evil.txt").exists()
            assert (Path(d) / "ok.txt").is_file()
            assert (Path(d) / "etc" / "evil.txt").is_file()


class TestOrganizeEdgeCases:
    def test_empty_input(self):
        from unigal.core.organize import plan_groups

        assert plan_groups([]) == {}

    def test_all_names_collapse_to_misc(self):
        from unigal.core.organize import plan_groups

        groups = plan_groups(["a", "b", "c"], threshold=2)
        flat = [n for v in groups.values() for n in v]
        assert sorted(flat) == ["a", "b", "c"]

    def test_index_bucketing_when_fragmented(self):
        from unigal.core.organize import plan_groups

        # 前缀各不同但都超阈值 -> 应触发序号分桶兜底
        names = [f"u{i}_" + "x" * 20 for i in range(50)]
        groups = plan_groups(names, threshold=10, min_group_size=100)
        flat = [n for v in groups.values() for n in v]
        assert len(flat) == len(names)


class TestBsdTarFallback:
    """用 mock 覆盖 bsdtar 分支——CI 在 Linux 也能执行。"""

    def test_fallback_list_failure(self, tmp_path, monkeypatch):
        import subprocess
        from unigal.core.container import _extract_rar_via_bsdtar

        class R:
            returncode = 1
            stdout = ""
            stderr = "bad"
        monkeypatch.setattr(subprocess, "run", lambda *a, **k: R())
        assert _extract_rar_via_bsdtar(
            tmp_path / "x.rar", tmp_path, 10**9, "fake-tar"
        ) is False

    def test_fallback_empty_list(self, tmp_path, monkeypatch):
        import subprocess
        from unigal.core.container import _extract_rar_via_bsdtar

        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        monkeypatch.setattr(subprocess, "run", lambda *a, **k: R())
        assert _extract_rar_via_bsdtar(
            tmp_path / "x.rar", tmp_path, 10**9, "fake-tar"
        ) is False

    def test_fallback_success_and_limit(self, tmp_path, monkeypatch):
        import subprocess
        from unigal.core.container import (
            ContainerError, _extract_rar_via_bsdtar,
        )

        class R:
            returncode = 0
            stdout = "a.txt\n"
            stderr = ""
        monkeypatch.setattr(subprocess, "run", lambda *a, **k: R())
        (tmp_path / "a.txt").write_bytes(b"x" * 100)
        assert _extract_rar_via_bsdtar(
            tmp_path / "x.rar", tmp_path, 10**9, "fake-tar"
        ) is True
        try:
            _extract_rar_via_bsdtar(tmp_path / "x.rar", tmp_path, 10, "fake-tar")
        except ContainerError:
            pass
        else:
            pytest.fail("should enforce size limit")

    def test_find_bsdtar_no_tar(self, monkeypatch):
        import shutil
        from unigal.core.container import _find_bsdtar

        monkeypatch.setattr(shutil, "which", lambda name: None)
        # 在 Linux 上 System32 路径不存在 -> None；Windows 上会返回系统路径
        import sys
        result = _find_bsdtar()
        if sys.platform != "win32":
            assert result is None


class TestRarFallbackDispatch:
    """覆盖 _extract_rar 的 rarfile 成功/失败与 fallback 派发。"""

    def test_rarfile_success_path(self, tmp_path, monkeypatch):
        pytest.importorskip("rarfile")
        import rarfile
        from unigal.core.container import _extract_rar

        class FakeInfo:
            isdir_result = False
            filename = "a.bin"
            file_size = 4

            def isdir(self):
                return self.isdir_result

        class FakeRar:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def infolist(self):
                return [FakeInfo()]

            def open(self, info):
                import io
                return io.BytesIO(b"data")

        monkeypatch.setattr(rarfile, "RarFile", lambda p: FakeRar())
        dest = tmp_path / "out"
        dest.mkdir()
        _extract_rar(tmp_path / "x.rar", dest, 10**9)
        assert (dest / "a.bin").read_bytes() == b"data"

    def test_rarfile_failure_uses_bsdtar(self, tmp_path, monkeypatch):
        pytest.importorskip("rarfile")
        import rarfile
        from unigal.core.container import _extract_rar

        def boom(p):
            raise RuntimeError("no backend")

        monkeypatch.setattr(rarfile, "RarFile", boom)
        monkeypatch.setattr(
            "unigal.core.container._find_bsdtar", lambda: "fake-tar"
        )
        called = []
        monkeypatch.setattr(
            "unigal.core.container._extract_rar_via_bsdtar",
            lambda p, d, limit, tool: (called.append(tool) or True),
        )
        _extract_rar(tmp_path / "x.rar", tmp_path, 10**9)
        assert called == ["fake-tar"]

    def test_no_backend_raises(self, tmp_path, monkeypatch):
        pytest.importorskip("rarfile")
        import rarfile
        from unigal.core.container import ContainerError, _extract_rar

        def boom(p):
            raise RuntimeError("no backend")

        monkeypatch.setattr(rarfile, "RarFile", boom)
        monkeypatch.setattr(
            "unigal.core.container._find_bsdtar", lambda: None
        )
        with pytest.raises(ContainerError, match="后端"):
            _extract_rar(tmp_path / "x.rar", tmp_path, 10**9)


class TestRarFallbackDispatch:
    """覆盖 _extract_rar 的 rarfile 成功/失败与 fallback 派发。"""

    def test_rarfile_success_path(self, tmp_path, monkeypatch):
        pytest.importorskip("rarfile")
        import rarfile
        from unigal.core.container import _extract_rar

        class FakeInfo:
            isdir_result = False
            filename = "a.bin"
            file_size = 4

            def isdir(self):
                return self.isdir_result

        class FakeRar:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def infolist(self):
                return [FakeInfo()]

            def open(self, info):
                import io
                return io.BytesIO(b"data")

        monkeypatch.setattr(rarfile, "RarFile", lambda p: FakeRar())
        dest = tmp_path / "out"
        dest.mkdir()
        _extract_rar(tmp_path / "x.rar", dest, 10**9)
        assert (dest / "a.bin").read_bytes() == b"data"

    def test_rarfile_failure_uses_bsdtar(self, tmp_path, monkeypatch):
        pytest.importorskip("rarfile")
        import rarfile
        from unigal.core.container import _extract_rar

        def boom(p):
            raise RuntimeError("no backend")

        monkeypatch.setattr(rarfile, "RarFile", boom)
        monkeypatch.setattr(
            "unigal.core.container._find_bsdtar", lambda: "fake-tar"
        )
        called = []
        monkeypatch.setattr(
            "unigal.core.container._extract_rar_via_bsdtar",
            lambda p, d, limit, tool: (called.append(tool) or True),
        )
        _extract_rar(tmp_path / "x.rar", tmp_path, 10**9)
        assert called == ["fake-tar"]

    def test_no_backend_raises(self, tmp_path, monkeypatch):
        pytest.importorskip("rarfile")
        import rarfile
        from unigal.core.container import ContainerError, _extract_rar

        def boom(p):
            raise RuntimeError("no backend")

        monkeypatch.setattr(rarfile, "RarFile", boom)
        monkeypatch.setattr(
            "unigal.core.container._find_bsdtar", lambda: None
        )
        with pytest.raises(ContainerError, match="后端"):
            _extract_rar(tmp_path / "x.rar", tmp_path, 10**9)


class TestOrganizeHelpers:
    """分类搬移的边界：重名、文件已被移走、搬移失败。"""

    def _result(self, paths):
        from unigal.core.models import ResourceItem, ResourceKind, UnpackResult

        r = UnpackResult(archive_path=Path("x.ovk"), engine_name="测试")
        for path in paths:
            item = ResourceItem(
                original_name=path.name, path=path, size=1, uncompressed_size=1
            )
            item.kind = ResourceKind.AUDIO
            r.items.append(item)
        return r

    def test_unique_appends_numeric_suffix(self, tmp_path):
        from unigal.core.batch import _unique

        used: dict = {}
        base = tmp_path / "a.png"
        assert _unique(base, used) == base
        assert _unique(base, used).name == "a_1.png"
        assert _unique(base, used).name == "a_2.png"

    def test_organize_moves_files_into_kind_dir(self, tmp_path):
        from unigal.core.batch import _organize_result

        src = tmp_path / "raw"
        src.mkdir()
        (src / "v1.ogg").write_bytes(b"OggS")
        result = self._result([src / "v1.ogg"])

        _organize_result(result, tmp_path / "pkg")

        assert (tmp_path / "pkg" / "audio" / "v1.ogg").is_file()
        assert result.items[0].path == tmp_path / "pkg" / "audio" / "v1.ogg"

    def test_organize_skips_missing_file(self, tmp_path):
        from unigal.core.batch import _organize_result

        result = self._result([tmp_path / "gone.ogg"])
        _organize_result(result, tmp_path / "pkg")
        assert not (tmp_path / "pkg" / "audio" / "gone.ogg").exists()
        assert result.items[0].path == tmp_path / "gone.ogg"

    def test_organize_keeps_going_when_move_fails(self, tmp_path, monkeypatch):
        """单个文件搬不动时记 warning，不能让整批失败。"""
        from unigal.core import batch

        src = tmp_path / "raw"
        src.mkdir()
        (src / "v1.ogg").write_bytes(b"OggS")
        result = self._result([src / "v1.ogg"])

        def boom(*_a, **_kw):
            raise OSError("磁盘满")

        monkeypatch.setattr(batch.shutil, "move", boom)
        batch._organize_result(result, tmp_path / "pkg")

        assert result.warnings and "分类移动失败" in result.warnings[0]
        assert (src / "v1.ogg").is_file(), "移动失败时文件应留在原处"

    def test_unique_name_avoids_existing_package_dir(self, tmp_path):
        from unigal.core.batch import _unique_name

        (tmp_path / "game").mkdir()
        assert _unique_name("game", tmp_path) == "game_1"
        (tmp_path / "game_1").mkdir()
        assert _unique_name("game", tmp_path) == "game_2"
        assert _unique_name("fresh", tmp_path) == "fresh"


class TestBatchDegradation:
    def test_container_source_is_reported(self, tmp_path, game_dir):
        z = tmp_path / "game.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.write(game_dir / "voice" / "v0001.ovk", "voice/v0001.ovk")
        rep = scan_unpack(z, tmp_path / "out", default_registry())
        assert rep.archives_found == 1
        assert any("压缩包" in e for e in rep.errors)

    def test_archive_failure_recorded_but_batch_continues(self, game_dir, tmp_path,
                                                         monkeypatch):
        """单包解包抛异常时记入 errors，其它包照常处理。"""
        from unigal.core.orchestrator import Orchestrator

        real = Orchestrator.unpack

        def flaky(self, archive_path, *args, **kwargs):
            if Path(archive_path).name == "v0001.ovk":
                raise RuntimeError("模拟解包崩溃")
            return real(self, archive_path, *args, **kwargs)

        monkeypatch.setattr(Orchestrator, "unpack", flaky)
        rep = scan_unpack(game_dir, tmp_path / "out", default_registry())

        assert rep.results == []
        assert len(rep.errors) == 1
        assert "模拟解包崩溃" in rep.errors[0]
        # 报告仍然要写出来，否则用户看不到失败原因
        assert (tmp_path / "out" / "unigal-scan-report.json").is_file()


class TestSingleFileStaging:
    """``SINGLE_FILE_EXTS``（.g00/.g01/.owp）走 staging 再按前缀分组。"""

    @pytest.fixture
    def g00_dir(self, tmp_path):
        from test_g00 import _build_type0

        game = tmp_path / "game"
        game.mkdir()
        (game / "ev001.g00").write_bytes(
            _build_type0(1, 1, b"\x10\x20\x30")
        )
        (game / "ev002.g00").write_bytes(
            _build_type0(1, 1, b"\x40\x50\x60")
        )
        return game

    def test_single_files_go_to_kind_group_dirs(self, g00_dir, tmp_path):
        out = tmp_path / "out"
        rep = scan_unpack(g00_dir, out, default_registry())

        assert rep.archives_found == 2
        assert rep.total_files == 2
        pngs = sorted(p.name for p in out.rglob("*.png"))
        assert len(pngs) == 2
        # staging 用完必须清掉，不能留垃圾目录
        assert not (out / "_staging").exists()

    def test_single_files_flat_mode(self, g00_dir, tmp_path):
        out = tmp_path / "out"
        rep = scan_unpack(
            g00_dir, out, default_registry(), organize_by_kind=False
        )
        assert rep.total_files == 2
        assert (out / "_all").is_dir()
        assert not (out / "_staging").exists()
