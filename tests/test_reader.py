"""归档文件读取层的测试。

重点是两条：
1. ``open_archive`` 真的用内存映射，而不是整包读入内存；
2. 内存占用与「单个文件大小」同阶，而不是与「归档总大小」同阶。
"""

from __future__ import annotations

import mmap
import tracemalloc
from pathlib import Path

import pytest

from unigal import default_registry
from unigal.core.orchestrator import Orchestrator
from unigal.core.reader import is_mapped, open_archive

from test_orchestrator import build_xp3


class TestOpenArchive:
    def test_returns_mmap_for_non_empty(self, tmp_path):
        p = tmp_path / "a.bin"
        p.write_bytes(b"hello world")
        with open_archive(p) as data:
            assert is_mapped(data)
            assert isinstance(data, mmap.mmap)
            assert len(data) == 11
            assert data[0:5] == b"hello"
            assert data[:] == b"hello world"

    def test_empty_file_yields_bytes(self, tmp_path):
        p = tmp_path / "empty.bin"
        p.write_bytes(b"")
        with open_archive(p) as data:
            assert data == b""
            assert not is_mapped(data)

    def test_mapping_closed_after_with(self, tmp_path):
        p = tmp_path / "a.bin"
        p.write_bytes(b"12345")
        with open_archive(p) as data:
            held = data
        with pytest.raises(ValueError):
            _ = held[0:1]  # 已关闭的 mmap 不可再切片

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(OSError):
            with open_archive(tmp_path / "nope.bin"):
                pass

    def test_slices_are_independent_bytes(self, tmp_path):
        p = tmp_path / "a.bin"
        p.write_bytes(b"abcdef")
        with open_archive(p) as data:
            piece = data[1:3]
        # 映射关闭后，切片结果仍然有效
        assert piece == b"bc"

    def test_large_file_not_fully_copied(self, tmp_path):
        p = tmp_path / "big.bin"
        p.write_bytes(b"x" * (4 * 1024 * 1024))
        tracemalloc.start()
        try:
            with open_archive(p) as data:
                assert len(data) == 4 * 1024 * 1024
                assert data[-1:] == b"x"
            _cur, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        # 映射不计入 Python 堆，峰值应远小于文件大小
        assert peak < 512 * 1024, f"峰值 {peak} 字节，疑似整包读入"


class TestUnpackMemory:
    """解包大归档时，Python 侧峰值分配应远小于归档总大小。"""

    def test_many_files_does_not_load_whole_archive(self, tmp_path):
        # 400 个文件 × 40 KiB ≈ 16 MiB 归档
        payload = b"z" * (40 * 1024)
        files = [(f"data/f{i:03d}.bin", payload) for i in range(400)]
        archive = tmp_path / "big.xp3"
        archive.write_bytes(build_xp3(files))
        assert archive.stat().st_size > 15 * 1024 * 1024

        orch = Orchestrator(default_registry())
        tracemalloc.start()
        try:
            result = orch.unpack(archive, tmp_path / "out")
            _cur, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

        assert result.total == 400
        # 整包读入会是 ~16 MiB；映射后只按单个文件（40 KiB）分配
        assert peak < 6 * 1024 * 1024, f"峰值 {peak} 字节，疑似整包读入"
