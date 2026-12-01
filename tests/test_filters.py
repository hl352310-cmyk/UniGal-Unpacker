"""选择性解包规则的测试。"""

from __future__ import annotations

import pytest

from unigal.core.filters import FilterSpec, matches


class TestMatches:
    def test_no_rules_keeps_everything(self):
        assert matches("cg/ev/a.png") is True
        assert matches("") is True

    def test_wildcard_extension(self):
        assert matches("cg/ev/a.png", include=["*.png"]) is True
        assert matches("cg/ev/a.tlg", include=["*.png"]) is False

    def test_star_spans_directories(self):
        # fnmatch 的 * 会跨目录，符合「找所有 png」的直觉
        assert matches("a/b/c/d.png", include=["*.png"]) is True

    def test_substring_pattern(self):
        assert matches("cg/ev/ev_ere_02.png", include=["ev"]) is True
        assert matches("cg/bg/bg01.png", include=["ev"]) is False

    def test_case_insensitive(self):
        assert matches("CG/EV/A.PNG", include=["*.png"]) is True
        assert matches("cg/ev/a.png", include=["EV"]) is True

    def test_exclude_wins_over_include(self):
        # 同时命中 include 与 exclude 时，以 exclude 为准
        assert matches("voice/bgm.ogg", include=["*.ogg"], exclude=["voice"]) is False
        assert matches("cg/a.ogg", include=["*.ogg"], exclude=["voice"]) is True

    def test_exclude_only(self):
        assert matches("voice/a.ogg", exclude=["voice"]) is False
        assert matches("cg/a.png", exclude=["voice"]) is True

    def test_character_class(self):
        assert matches("v1.ogg", include=["v[0-9].ogg"]) is True
        assert matches("vx.ogg", include=["v[0-9].ogg"]) is False

    def test_backslashes_normalized(self):
        assert matches("cg\\ev\\a.png", include=["cg/ev/*"]) is True

    def test_empty_patterns_ignored(self):
        assert matches("a.png", include=["", "  "]) is True
        assert matches("a.png", exclude=[""]) is True


class TestFilterSpec:
    def test_active_flag(self):
        assert FilterSpec().active is False
        assert FilterSpec(include=["*.png"]).active is True
        assert FilterSpec(exclude=["*.ogg"]).active is True
        assert FilterSpec(include=["  "]).active is False

    def test_callable(self):
        spec = FilterSpec(include=["*.tlg"])
        assert spec("bg/a.tlg")
        assert not spec("bg/a.ogg")

    def test_multiple_includes_are_or(self):
        spec = FilterSpec(include=["*.png", "*.tlg"])
        assert spec("a.png") and spec("a.tlg") and not spec("a.ogg")

    @pytest.mark.parametrize(
        "name,expected",
        [
            ("cg/bg/01.png", True),    # include 命中，未触碰 exclude
            ("cg/ev/01.png", False),   # 被 exclude 压掉
            ("voice/01.ogg", False),   # 不在 include 内
        ],
    )
    def test_include_and_exclude_combined(self, name, expected):
        spec = FilterSpec(include=["*.png", "*.tlg"], exclude=["*ev*"])
        assert spec(name) is expected
