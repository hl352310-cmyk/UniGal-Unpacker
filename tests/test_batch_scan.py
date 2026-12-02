"""扫描 / 压缩包 / 批量分类的输出测试（合成样本，无版权素材依赖）。"""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest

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
        assert seen == [(1, 1, "v0001.ovk")]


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
        p = Path(r"D:/GAL/(無修正ゲーム) 千恋万花 中国語版/fontfix.rar")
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
        p = Path(r"D:/GAL/(無修正ゲーム) 千恋万花 中国語版/fontfix.rar")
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
