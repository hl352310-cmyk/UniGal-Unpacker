"""``tests/_samples.py`` 样本路径解析契约。

锁死 1.5.0 引入的「环境变量优先 + 历史回退」语义，以及 ``resolve_hint``
对旧格式清单里非占位符路径的兼容行为（CHANGELOG P2 遗留项）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from tests import _samples
from tests._samples import resolve_env, resolve_hint, sample_root


class TestResolveEnv:
    def test_environment_variable_takes_priority(self, monkeypatch):
        monkeypatch.setenv("UNIGAL_SAMPLE_ROOT", "E:/custom/samples")
        assert resolve_env("UNIGAL_SAMPLE_ROOT") == Path("E:/custom/samples")

    def test_falls_back_to_legacy_default(self, monkeypatch):
        monkeypatch.delenv("UNIGAL_SAMPLE_ROOT", raising=False)
        assert resolve_env("UNIGAL_SAMPLE_ROOT") == Path("D:/GAL")

    def test_unknown_slot_raises(self):
        with pytest.raises(KeyError, match="未知样本环境变量"):
            resolve_env("UNIGAL_SAMPLE_DOES_NOT_EXIST")

    def test_all_documented_slots_are_resolvable(self):
        assert set(_samples._LEGACY_ROOTS) == {
            "UNIGAL_SAMPLE_ROOT",
            "UNIGAL_SAMPLE_ROOT_1",
            "UNIGAL_SAMPLE_ROOT_2",
            "UNIGAL_SAMPLE_ROOT_PAK",
            "UNIGAL_SAMPLE_ROOT_PIMG",
            "UNIGAL_SAMPLE_PIMG",
            "UNIGAL_SAMPLE_PIMG_LAYERED",
            "UNIGAL_SAMPLE_CZ4",
            "UNIGAL_PSB_SAMPLES",
        }
        for env_name in _samples._LEGACY_ROOTS:
            assert isinstance(resolve_env(env_name), Path)


class TestSampleRoot:
    def test_default_and_suffixes(self, monkeypatch):
        monkeypatch.setenv("UNIGAL_SAMPLE_ROOT_1", "E:/s1")
        assert sample_root() == Path("D:/GAL")
        assert sample_root("_1") == Path("E:/s1")

    def test_unknown_suffix_raises(self):
        with pytest.raises(KeyError, match="未知样本槽位"):
            sample_root("_NOPE")


class TestResolveHint:
    def test_placeholder_uses_env(self, monkeypatch):
        monkeypatch.setenv("UNIGAL_SAMPLE_ROOT_2", "E:/s2")
        assert resolve_hint("$UNIGAL_SAMPLE_ROOT_2") == Path("E:/s2")

    @pytest.mark.parametrize("hint", ["D:/legacy/sample.xp3", "relative/pimg.bin"])
    def test_legacy_plain_path_still_supported(self, hint):
        # P2 遗留：兼容旧清单里的非占位符路径，不强制改写历史清单
        assert resolve_hint(hint) == Path(hint)
