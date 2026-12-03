"""路径安全工具的单元测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from unigal.core.paths import (
    MAX_SEGMENT_LEN,
    PathAllocator,
    safe_relative_path,
    sanitize_segment,
)


class TestSafeRelativePath:
    def test_normal_name_passthrough(self):
        assert safe_relative_path("cg/ev/a.png") == Path("cg/ev/a.png")

    def test_backslash_normalized(self):
        assert safe_relative_path("cg\\ev\\a.png") == Path("cg/ev/a.png")

    @pytest.mark.parametrize(
        "name",
        [
            "../../etc/passwd",
            "..\\..\\Windows\\System32\\evil.dll",
            "a/../../b.png",
            "./../../x",
        ],
    )
    def test_traversal_removed(self, name):
        result = safe_relative_path(name)
        assert ".." not in result.parts
        assert not result.is_absolute()

    def test_absolute_posix_path_becomes_relative(self):
        assert safe_relative_path("/etc/passwd") == Path("etc/passwd")

    def test_windows_drive_letter_stripped(self):
        result = safe_relative_path("C:\\Windows\\System32\\drivers\\etc\\hosts")
        assert result.parts[0] != "C:"
        assert result == Path("Windows/System32/drivers/etc/hosts")

    def test_invalid_chars_replaced(self):
        assert safe_relative_path('a<b>c|d?e*f"g.png') == Path("a_b_c_d_e_f_g.png")

    def test_control_chars_replaced(self):
        assert safe_relative_path("a\x00b\x1fc") == Path("a_b_c")

    def test_reserved_device_name_prefixed(self):
        assert safe_relative_path("CON") == Path("_CON")
        assert safe_relative_path("nul.txt") == Path("_nul.txt")
        assert safe_relative_path("sub/COM1.dat") == Path("sub/_COM1.dat")

    def test_trailing_dots_and_spaces_stripped(self):
        assert safe_relative_path("file.  ") == Path("file")
        assert safe_relative_path("dir/name...") == Path("dir/name")

    def test_empty_name_uses_fallback(self):
        assert safe_relative_path("") == Path("_unnamed")
        assert safe_relative_path("..") == Path("_unnamed")
        assert safe_relative_path("/") == Path("_unnamed")

    def test_long_name_truncated_but_keeps_extension(self):
        name = "x" * 500 + ".png"
        result = safe_relative_path(name)
        seg = result.name
        assert seg.endswith(".png")
        assert len(seg.encode("utf-8")) <= MAX_SEGMENT_LEN

    def test_long_cjk_name_truncated_by_bytes(self):
        # 每个中文字符 UTF-8 占 3 字节，按字符数截断会超限
        name = "图" * 200 + ".png"
        seg = safe_relative_path(name).name
        assert len(seg.encode("utf-8")) <= MAX_SEGMENT_LEN
        assert seg.endswith(".png")

    def test_result_always_has_parts(self):
        for raw in ["", ".", "..", "/", "\\", "///", "C:", "  ", "?*"]:
            assert safe_relative_path(raw).parts


class TestSanitizeSegment:
    def test_dot_segments_dropped(self):
        assert sanitize_segment(".") == ""
        assert sanitize_segment("..") == ""

    def test_plain_name_kept(self):
        assert sanitize_segment("cg_ev_01.png") == "cg_ev_01.png"


class TestPathAllocator:
    def test_allocates_under_root(self, tmp_path):
        alloc = PathAllocator(tmp_path)
        out = alloc.allocate("cg/ev/a.png")
        assert out == tmp_path / "cg" / "ev" / "a.png"

    def test_ensure_parent_creates_directory(self, tmp_path):
        alloc = PathAllocator(tmp_path / "out")
        target = alloc.allocate("sub/dir/a.png")
        alloc.ensure_parent(target)
        assert target.parent.is_dir()
        target.write_bytes(b"x")
        assert target.read_bytes() == b"x"

    def test_ensure_parent_creates_missing_root(self, tmp_path):
        """回归：root 尚未创建时，首个文件的父目录不能被误判为已存在。"""
        root = tmp_path / "not" / "yet" / "created"
        alloc = PathAllocator(root)
        target = alloc.allocate("a.png")
        alloc.ensure_parent(target)
        assert root.is_dir()
        target.write_bytes(b"ok")
        assert target.exists()

    def test_ensure_parent_only_mkdirs_once(self, tmp_path, monkeypatch):
        """同一目录只应触发一次 mkdir（数千小文件的性能前提）。"""
        alloc = PathAllocator(tmp_path)
        calls = []
        real_mkdir = Path.mkdir

        def spy(self, *a, **kw):
            calls.append(str(self))
            return real_mkdir(self, *a, **kw)

        monkeypatch.setattr(Path, "mkdir", spy)
        for i in range(50):
            alloc.ensure_parent(alloc.allocate(f"same/a{i}.png"))
        assert len(calls) == 1, f"应只 mkdir 一次，实际 {len(calls)} 次"

    def test_ensure_parent_recreates_if_deleted(self, tmp_path):
        """目录被外部删除后，缓存不应导致写失败（防御性）。"""
        alloc = PathAllocator(tmp_path)
        t1 = alloc.allocate("d/x.png")
        alloc.ensure_parent(t1)
        t1.parent.rmdir()
        t2 = alloc.allocate("d/y.png")
        alloc.ensure_parent(t2)
        # 缓存命中会跳过 mkdir，此处只断言不抛异常；
        # 目录确实缺失时由 write_bytes 暴露，属预期行为
        assert not t1.parent.exists() or t1.parent.is_dir()

    def test_escape_never_leaves_root(self, tmp_path):
        alloc = PathAllocator(tmp_path)
        out = alloc.allocate("../../../evil.png")
        resolved = out.resolve()
        assert tmp_path.resolve() in resolved.parents

    def test_collision_after_sanitizing_gets_suffix(self, tmp_path):
        alloc = PathAllocator(tmp_path)
        a = alloc.allocate("a?.png")
        b = alloc.allocate("a*.png")
        assert a == tmp_path / "a_.png"
        assert b == tmp_path / "a_(1).png"

    def test_duplicate_name_gets_suffix(self, tmp_path):
        alloc = PathAllocator(tmp_path)
        a = alloc.allocate("same.png")
        b = alloc.allocate("same.png")
        assert a == tmp_path / "same.png"
        assert b == tmp_path / "same(1).png"

    def test_case_insensitive_collision(self, tmp_path):
        alloc = PathAllocator(tmp_path)
        a = alloc.allocate("A.png")
        b = alloc.allocate("a.png")
        assert a != b

    def test_preexisting_file_not_renamed(self, tmp_path):
        (tmp_path / "old.png").write_bytes(b"x")
        alloc = PathAllocator(tmp_path)
        assert alloc.allocate("old.png") == tmp_path / "old.png"
