"""``OutputSink`` 单元测试。

覆盖迁移所依赖的全部语义契约：路径安全、重名后缀、分类、进度开关、
失败语义（写盘异常必须上抛，只有显式 fail() 才记 failed）。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from unigal.core.models import ResourceKind, UnpackResult
from unigal.core.sink import OutputSink


def _result() -> UnpackResult:
    return UnpackResult(archive_path=Path("x.xp3"), engine_name="test")


class TestWrite:
    def test_write_creates_file_and_item(self, tmp_path):
        res = _result()
        sink = OutputSink(tmp_path / "out", res, total=1)
        item = sink.write(0, "dir/a.bin", b"hello")

        assert item in res.items
        assert res.total == 1
        assert item.original_name == "dir/a.bin"
        assert item.path == tmp_path / "out" / "dir" / "a.bin"
        assert item.path.read_bytes() == b"hello"
        assert item.size == 5
        assert item.uncompressed_size == 5
        assert item.compressed is False
        assert item.metadata == {}

    def test_explicit_sizes_and_metadata_are_kept(self, tmp_path):
        res = _result()
        sink = OutputSink(tmp_path / "out", res)
        item = sink.write(
            0,
            "a.ogg",
            b"1234",
            size=99,
            uncompressed_size=123,
            compressed=True,
            metadata={"k": "v"},
        )
        assert (item.size, item.uncompressed_size, item.compressed) == (99, 123, True)
        assert item.metadata == {"k": "v"}
        # 传入的 dict 被复制，调用方后续修改不影响 item
        src = {"a": 1}
        item2 = sink.write(1, "b.ogg", b"x", metadata=src)
        src["a"] = 2
        assert item2.metadata == {"a": 1}

    def test_duplicate_names_get_numbered_suffix(self, tmp_path):
        res = _result()
        sink = OutputSink(tmp_path / "out", res)
        a = sink.write(0, "sub/ev.png", b"a")
        b = sink.write(1, "sub/ev.png", b"b")
        c = sink.write(2, "SUB/EV.PNG", b"c")  # Windows 大小写不敏感去重
        assert a.path.name == "ev.png"
        assert b.path.name == "ev(1).png"
        # 去重按小写比较，名字本身保留原始大小写
        assert c.path.name == "EV(2).PNG"
        assert c.path.read_bytes() == b"c"

    def test_traversal_stays_inside_output_dir(self, tmp_path):
        res = _result()
        out = tmp_path / "out"
        sink = OutputSink(out, res)
        item = sink.write(0, "../../escape.txt", b"x")
        resolved = item.path.resolve()
        assert out.resolve() in resolved.parents
        assert resolved.name == "escape.txt"
        assert not (tmp_path / "escape.txt").exists()

    def test_absolute_and_illegal_chars_sanitized(self, tmp_path):
        res = _result()
        out = tmp_path / "out"
        sink = OutputSink(out, res)
        item = sink.write(0, "/etc/passwd", b"x")
        # 绝对路径被降级为 output_dir 下的相对路径（保留层级）
        assert item.path == out / "etc" / "passwd"
        item2 = sink.write(1, 'a<b>c:"d|e?f*g', b"y")
        assert item2.path.parent == out
        assert out.resolve() in item2.path.resolve().parents

    def test_write_failure_propagates(self, tmp_path, monkeypatch):
        res = _result()
        sink = OutputSink(tmp_path / "out", res, total=1)

        def boom(self, data):
            raise OSError("disk full")

        monkeypatch.setattr(Path, "write_bytes", boom)
        with pytest.raises(OSError, match="disk full"):
            sink.write(0, "a.bin", b"x")
        # 写盘失败不得产生 item，也不得记 failed
        assert res.items == []
        assert res.failed == 0
        assert res.warnings == []

    def test_write_bytes_low_level(self, tmp_path):
        res = _result()
        sink = OutputSink(tmp_path / "out", res)
        p = sink.allocate("a/b.txt")
        sink.write_bytes(p, b"data")
        assert p.read_bytes() == b"data"
        assert res.items == []


class TestClassify:
    def test_classify_false_gives_other(self, tmp_path):
        res = _result()
        sink = OutputSink(
            tmp_path / "out", res, classify=False,
            classifier=lambda name: ResourceKind.AUDIO,
        )
        item = sink.write(0, "a.ogg", b"x")
        assert item.kind is ResourceKind.OTHER

    def test_classifier_used_when_enabled(self, tmp_path):
        res = _result()
        sink = OutputSink(
            tmp_path / "out", res, classify=True,
            classifier=lambda name: (
                ResourceKind.AUDIO if name.endswith(".ogg") else ResourceKind.OTHER
            ),
        )
        assert sink.write(0, "a.ogg", b"x").kind is ResourceKind.AUDIO

    def test_no_classifier_gives_other(self, tmp_path):
        res = _result()
        sink = OutputSink(tmp_path / "out", res, classify=True)
        assert sink.write(0, "a.ogg", b"x").kind is ResourceKind.OTHER

    def test_explicit_kind_overrides_classifier(self, tmp_path):
        res = _result()
        sink = OutputSink(
            tmp_path / "out", res, classify=True,
            classifier=lambda name: ResourceKind.SCRIPT,
        )
        item = sink.write(0, "a.ogg", b"x", kind=ResourceKind.AUDIO)
        assert item.kind is ResourceKind.AUDIO
        # classify=False 时显式 kind 同样生效（g00/ovk 分支依赖）
        sink2 = OutputSink(tmp_path / "out2", _result(), classify=False)
        assert sink2.write(0, "a.bin", b"x", kind=ResourceKind.EVENT_CG).kind is \
            ResourceKind.EVENT_CG

    def test_make_item_default_uncompressed_equals_size(self, tmp_path):
        res = _result()
        sink = OutputSink(tmp_path / "out", res)
        p = sink.allocate("a.bin")
        sink.write_bytes(p, b"z")
        item = sink.make_item("a.bin", p, size=7)
        assert item.uncompressed_size == 7
        assert item.size == 7
        assert res.items[-1] is item


class TestFiltersAndProgress:
    def test_keep_without_filters_is_true(self, tmp_path):
        sink = OutputSink(tmp_path / "out", _result())
        assert sink.keep("anything") is True
        assert sink.keep("") is True

    def test_keep_delegates_to_filters(self, tmp_path):
        class _OnlyOgg:
            def keep(self, name: str) -> bool:
                return name.endswith(".ogg")

        sink = OutputSink(tmp_path / "out", _result(), filters=_OnlyOgg())
        assert sink.keep("a.ogg") is True
        assert sink.keep("a.png") is False

    def test_skip_counts_and_ticks(self, tmp_path):
        res = _result()
        seen: list[tuple[int, int]] = []
        sink = OutputSink(
            tmp_path / "out", res, total=2,
            progress=lambda d, t: seen.append((d, t)),
        )
        sink.skip(0)
        assert res.skipped == 1
        assert res.failed == 0
        assert seen == [(1, 2)]

    def test_skip_no_tick_when_progress_on_skip_false(self, tmp_path):
        res = _result()
        seen: list[tuple[int, int]] = []
        sink = OutputSink(
            tmp_path / "out", res, total=3,
            progress=lambda d, t: seen.append((d, t)),
            progress_base=0,
            progress_on_skip=False,
        )
        sink.skip(1)
        assert res.skipped == 1
        assert seen == []
        # 显式 tick=True 仍可强制推进
        sink.skip(2, tick=True)
        assert seen == [(2, 3)]

    def test_progress_base_zero_uses_raw_index(self, tmp_path):
        seen: list[tuple[int, int]] = []
        sink = OutputSink(
            tmp_path / "out", _result(), total=3,
            progress=lambda d, t: seen.append((d, t)),
            progress_base=0,
        )
        sink.tick(1)
        sink.tick(2)
        sink.tick(3)
        assert seen == [(1, 3), (2, 3), (3, 3)]

    def test_progress_base_one_offsets_index(self, tmp_path):
        seen: list[tuple[int, int]] = []
        sink = OutputSink(
            tmp_path / "out", _result(), total=3,
            progress=lambda d, t: seen.append((d, t)),
        )
        for i in range(3):
            sink.tick(i)
        assert seen == [(1, 3), (2, 3), (3, 3)]

    def test_write_tick_false_suppresses_callback(self, tmp_path):
        seen: list[tuple[int, int]] = []
        sink = OutputSink(
            tmp_path / "out", _result(), total=1,
            progress=lambda d, t: seen.append((d, t)),
        )
        sink.write(0, "a.bin", b"x", tick=False)
        assert seen == []

    def test_no_progress_callback_is_safe(self, tmp_path):
        sink = OutputSink(tmp_path / "out", _result(), total=1)
        sink.tick(0)
        sink.skip(0)
        sink.fail(0, "m")
        assert sink.result.skipped == 1
        assert sink.result.failed == 1


class TestFail:
    def test_fail_records_warning_and_failed(self, tmp_path):
        res = _result()
        seen: list[tuple[int, int]] = []
        sink = OutputSink(
            tmp_path / "out", res, total=2,
            progress=lambda d, t: seen.append((d, t)),
        )
        sink.fail(1, "提取失败 a.bin: boom")
        assert res.failed == 1
        assert res.warnings == ["提取失败 a.bin: boom"]
        # 默认 progress_on_error=False → 不 tick
        assert seen == []

    def test_fail_ticks_when_progress_on_error_true(self, tmp_path):
        res = _result()
        seen: list[tuple[int, int]] = []
        sink = OutputSink(
            tmp_path / "out", res, total=2,
            progress=lambda d, t: seen.append((d, t)),
            progress_on_error=True,
        )
        sink.fail(0, "x")
        assert seen == [(1, 2)]

    def test_fail_explicit_tick_overrides(self, tmp_path):
        res = _result()
        seen: list[tuple[int, int]] = []
        sink = OutputSink(
            tmp_path / "out", res, total=1,
            progress=lambda d, t: seen.append((d, t)),
            progress_on_error=False,
        )
        sink.fail(0, "x", tick=True)
        assert seen == [(1, 1)]
        assert res.failed == 1
