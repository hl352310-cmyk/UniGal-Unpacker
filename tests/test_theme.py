"""主题系统测试（无头模式）。"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6", reason="主题测试需要 PySide6")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from unigal.gui.theme import (  # noqa: E402
    SEEDS,
    ThemeManager,
    derive_palette,
    build_qpalette,
    build_qss,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def settings(tmp_path):
    return QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)


class TestPalette:
    def test_all_seeds_produce_valid_colors(self):
        assert len(SEEDS) == 9
        for seed in SEEDS:
            p = derive_palette(seed, dark=False)
            for name in (
                "primary", "on_primary", "primary_container", "secondary",
                "surface", "surface_variant", "on_surface", "on_surface_variant",
                "outline", "success", "warning", "danger",
            ):
                value = getattr(p, name)
                assert value.startswith("#") and len(value) == 7, (seed, name, value)
                int(value[1:], 16)

    def test_dark_and_light_differ(self):
        light = derive_palette("indigo", dark=False)
        dark = derive_palette("indigo", dark=True)
        assert light.surface != dark.surface
        assert light.on_surface != dark.on_surface

    def test_oled_overrides_four_colors(self):
        dark = derive_palette("indigo", dark=True)
        oled = derive_palette("indigo", dark=True, oled=True)
        assert oled.surface == "#000000"
        assert oled.on_surface == "#FFFFFF"
        assert oled.on_primary == "#000000"
        assert oled.surface != dark.surface

    def test_qpalette_has_disabled_role(self):
        pal = build_qpalette(derive_palette("blue", dark=False))
        from PySide6.QtGui import QPalette
        assert pal.color(QPalette.Window).isValid()
        assert pal.color(QPalette.Disabled, QPalette.Text).alpha() < 255

    def test_qss_contains_tokens(self):
        qss = build_qss(derive_palette("blue", dark=False))
        for token in ("border-radius: 10px", "font-size: 13px", "QProgressBar"):
            assert token in qss


class TestThemeManager:
    def test_persistence(self, settings, qapp):
        tm = ThemeManager(settings)
        tm.set(mode="dark", seed="blue", oled=True)
        reloaded = ThemeManager(settings)
        assert (reloaded.mode, reloaded.seed, reloaded.oled) == ("dark", "blue", True)

    def test_apply(self, settings, qapp):
        tm = ThemeManager(settings)
        tm.set(mode="light", seed="teal")
        tm.apply(qapp)  # 不应抛异常
        assert tm.palette(qapp).primary.startswith("#")

    def test_system_mode(self, settings, qapp):
        tm = ThemeManager(settings)
        tm.set(mode="system")
        # 只验证能派生，不强求具体明暗（依赖系统设置）
        assert tm.palette(qapp).surface.startswith("#")
