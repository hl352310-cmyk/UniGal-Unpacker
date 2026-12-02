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
