"""主题系统：由单一 seed 色派生语义色，生成 QPalette 与 QSS。

设计借鉴 Material 3 的 colorSchemeSeed 思路，但不复制 Kazumi 代码。
实现为简化的 HSL tonal palette，仅用标准库，兼容 Python 3.9+。

对外接口
--------
- SEEDS: 9 个可选 seed 色的有序字典（名称 -> 十六进制）
- ThemeManager(settings): 负责持久化与构建 QPalette/QSS
  - mode: "system" / "light" / "dark"
  - seed: SEEDS 的键名
  - oled: bool（仅暗色下有效，4 处纯黑覆盖）
  - apply(app): 应用 QPalette + QSS 到 QApplication
  - qss(): 返回样式表字符串
"""

from __future__ import annotations

import colorsys
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette

# 9 个 seed 色（名称保持 Kazumi 的中文语义，色值为通用 Material 色）
SEEDS: dict[str, str] = {
    "green": "#4CAF50",
    "teal": "#009688",
    "blue": "#2196F3",
    "indigo": "#3F51B5",
    "purple": "#6750A4",
    "pink": "#E91E63",
    "yellow": "#FBC02D",
    "orange": "#FB8C00",
    "deep_orange": "#E64A19",
}

# 尺寸令牌（与 Kazumi 摘录一致）
CARD_SPACE = 8
SAFE_SPACE = 12
MD_RADIUS = 10
IMG_RADIUS = 12

# 字号
FS_CAPTION = 12
FS_BODY = 13
FS_SUBTITLE = 15
FS_TITLE = 20


@dataclass(frozen=True)
class Palette:
    """语义色集合，值为 ``#RRGGBB`` 字符串。"""

    primary: str
    on_primary: str
    primary_container: str
    secondary: str
    surface: str
    surface_variant: str
    on_surface: str
    on_surface_variant: str
    outline: str
    success: str
    warning: str
    danger: str

    def qcolor(self, name: str) -> QColor:
        return QColor(getattr(self, name))


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    v = value.lstrip("#")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, int(x))) for x in rgb))


def _shift(hex_color: str, *, lightness: float, saturation: float | None = None) -> str:
    """在 HSL 空间调整明度/饱和度，返回新十六进制色。"""
    r, g, b = (c / 255 for c in _hex_to_rgb(hex_color))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    l = max(0.0, min(1.0, l + lightness))
    if saturation is not None:
        s = max(0.0, min(1.0, saturation))
    return _rgb_to_hex(tuple(c * 255 for c in colorsys.hls_to_rgb(h, l, s)))


def _on_color(background: str) -> str:
    """按亮度选黑/白前景，保证对比度。"""
    r, g, b = _hex_to_rgb(background)
    # 感知亮度（ITU-R BT.709）
    return "#000000" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#FFFFFF"


def derive_palette(seed: str, dark: bool, oled: bool = False) -> Palette:
    """由 seed 色派生明暗语义色。

    OLED 仅在 dark 下覆盖 4 处：surface 纯黑、onSurface 白、
    onPrimary/onSecondary 黑（与 Kazumi 摘录一致）。
    """
    base = SEEDS.get(seed, SEEDS["indigo"])
    primary = base if not dark else _shift(base, lightness=0.10, saturation=0.62)

    if dark:
        surface = "#000000" if oled else "#121212"
        surface_variant = "#1E1E1E" if not oled else "#0A0A0A"
        on_surface = "#FFFFFF"
        on_surface_variant = "#C8C8C8"
        outline = "#49454F"
        primary_container = _shift(base, lightness=-0.28, saturation=0.35)
        secondary = _shift(base, lightness=0.05, saturation=0.24)
    else:
        surface = "#FFFFFF"
        surface_variant = "#F5F5F5"
        on_surface = "#1A1A1A"
        on_surface_variant = "#49454F"
        outline = "#79747E"
        primary_container = _shift(base, lightness=0.36, saturation=0.55)
        secondary = _shift(base, lightness=0.22, saturation=0.20)

    on_primary = "#000000" if (dark and oled) else _on_color(primary)

    return Palette(
        primary=primary,
        on_primary=on_primary,
        primary_container=primary_container,
        secondary=secondary,
        surface=surface,
        surface_variant=surface_variant,
        on_surface=on_surface,
        on_surface_variant=on_surface_variant,
        outline=outline,
        success="#2E7D32" if not dark else "#81C784",
        warning="#F9A825" if not dark else "#FFB74D",
        danger="#C62828" if not dark else "#EF5350",
    )


def build_qpalette(p: Palette) -> QPalette:
    """把语义色映射为 Qt 调色板（含 Disabled 角色）。"""
    pal = QPalette()
    pal.setColor(QPalette.Window, p.qcolor("surface"))
    pal.setColor(QPalette.WindowText, p.qcolor("on_surface"))
    pal.setColor(QPalette.Base, p.qcolor("surface"))
    pal.setColor(QPalette.AlternateBase, p.qcolor("surface_variant"))
    pal.setColor(QPalette.Text, p.qcolor("on_surface"))
    pal.setColor(QPalette.ToolTipBase, p.qcolor("surface_variant"))
    pal.setColor(QPalette.ToolTipText, p.qcolor("on_surface"))
    pal.setColor(QPalette.Button, p.qcolor("surface_variant"))
    pal.setColor(QPalette.ButtonText, p.qcolor("on_surface"))
    pal.setColor(QPalette.Highlight, p.qcolor("primary"))
    pal.setColor(QPalette.HighlightedText, p.qcolor("on_primary"))
    pal.setColor(QPalette.Link, p.qcolor("primary"))

    # 禁用态前景色 = onSurface 38% 透明（Kazumi 摘录规范）
    disabled = p.qcolor("on_surface")
    disabled.setAlpha(97)  # 0.38 * 255
    for role in (
        QPalette.WindowText, QPalette.Text, QPalette.ButtonText,
        QPalette.HighlightedText, QPalette.Link,
    ):
        pal.setColor(QPalette.Disabled, role, disabled)
    return pal


def build_qss(p: Palette) -> str:
    """生成统一样式表：圆角 / 间距 / 字号 / 状态色。"""
    return f"""
* {{
    font-family: "MiSans, Microsoft YaHei, sans-serif";
    font-size: {FS_BODY}px;
    color: {p.on_surface};
}}
QMainWindow, QWidget#central {{
    background: {p.surface};
}}
QPushButton {{
    background: {p.primary};
    color: {p.on_primary};
    border: none;
    border-radius: {MD_RADIUS}px;
    padding: 8px 16px;
    font-weight: 600;
}}
QPushButton:hover {{ background: {_shift(p.primary, lightness=0.06)}; }}
QPushButton:pressed {{ background: {_shift(p.primary, lightness=-0.06)}; }}
QPushButton:disabled {{
    background: {p.surface_variant};
    color: {p.on_surface_variant};
}}
QPushButton#secondary {{
    background: {p.surface_variant};
    color: {p.on_surface};
    border: 1px solid {p.outline};
}}
QCheckBox, QRadioButton {{ spacing: {SAFE_SPACE}px; }}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
    background: {p.surface_variant};
    color: {p.on_surface};
    border: 1px solid {p.outline};
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 24px;
}}
QComboBox::drop-down {{ border: none; }}
QProgressBar {{
    background: {p.surface_variant};
    border-radius: 8px;
    height: 10px;
    text-align: center;
}}
QProgressBar::chunk {{ background: {p.primary}; border-radius: 8px; }}
QPlainTextEdit, QTextEdit {{
    background: {p.surface_variant};
    color: {p.on_surface};
    border: 1px solid {p.outline};
    border-radius: {MD_RADIUS}px;
    padding: {CARD_SPACE}px;
}}
QFrame#card {{
    background: {p.surface_variant};
    border-radius: {IMG_RADIUS}px;
    padding: {SAFE_SPACE}px;
}}
QLabel#title {{ font-size: {FS_TITLE}px; font-weight: 700; }}
QLabel#subtitle {{ font-size: {FS_SUBTITLE}px; color: {p.on_surface_variant}; }}
QLabel#hint {{ font-size: {FS_CAPTION}px; color: {p.on_surface_variant}; }}
QListWidget#rail {{
    background: {p.surface_variant};
    border: none;
    border-radius: {MD_RADIUS}px;
    padding: {CARD_SPACE}px;
}}
QListWidget#rail::item {{
    padding: 10px 12px;
    border-radius: 8px;
    margin: 2px 0;
}}
QListWidget#rail::item:selected {{ background: {p.primary_container}; color: {p.on_surface}; }}
QGroupBox {{
    border: 1px solid {p.outline};
    border-radius: {MD_RADIUS}px;
    margin-top: 12px;
    padding: {SAFE_SPACE}px;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; }}
QToolTip {{
    background: {p.surface_variant};
    color: {p.on_surface};
    border: 1px solid {p.outline};
    padding: 4px 8px;
}}
"""


class ThemeManager:
    """主题配置与持久化。"""

    def __init__(self, settings):
        self.settings = settings
        self.mode = str(settings.value("theme_mode", "system"))
        self.seed = str(settings.value("theme_seed", "indigo"))
        self.oled = str(settings.value("theme_oled", "false")).lower() == "true"

    def set(self, *, mode: str | None = None, seed: str | None = None,
            oled: bool | None = None) -> None:
        if mode is not None:
            self.mode = mode
            self.settings.setValue("theme_mode", mode)
        if seed is not None:
            self.seed = seed
            self.settings.setValue("theme_seed", seed)
        if oled is not None:
            self.oled = oled
            self.settings.setValue("theme_oled", "true" if oled else "false")

    def _is_dark(self, app) -> bool:
        if self.mode == "dark":
            return True
        if self.mode == "light":
            return False
        # system：跟随系统主题
        scheme = app.styleHints().colorScheme()
        return scheme == Qt.ColorScheme.Dark

    def palette(self, app) -> Palette:
        return derive_palette(
            self.seed, dark=self._is_dark(app), oled=self.oled
        )

    def apply(self, app) -> None:
        p = self.palette(app)
        app.setPalette(build_qpalette(p))
        app.setStyleSheet(build_qss(p))
