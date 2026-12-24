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
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap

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

#: seed 的中文显示名（设置页用；key 仍是存储值）
SEED_LABELS: dict[str, str] = {
    "green": "绿",
    "teal": "青",
    "blue": "蓝",
    "indigo": "靛蓝",
    "purple": "紫罗兰",
    "pink": "粉",
    "yellow": "黄",
    "orange": "橙",
    "deep_orange": "深橙",
}

# 动效时长令牌（毫秒）与统一缓动
DURATION_MICRO = 120    # hover / 按下
DURATION_SHORT = 160    # 导航切换 / 展开收起
DURATION_MEDIUM = 240   # 页面淡入 / 状态转换


def anim_duration(ms: int, app=None) -> int:
    """尊重系统「减少动画」设置：开启时所有动效时长归零。

    Qt 6 的 QStyleHints.animationDuration() 返回系统建议时长；
    某些平台返回 0 即代表用户要求减少动画。
    """
    if app is None:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
    if app is None:
        return ms
    try:
        hints = app.styleHints()
        system_ms = hints.animationDuration()
        if system_ms == 0:
            return 0
    except (AttributeError, RuntimeError):
        pass
    return ms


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
    #: 第三色相与 5 档卡片色（配色体系升级；默认值兼容旧构造点）
    tertiary: str = "#6750A4"
    on_tertiary: str = "#FFFFFF"
    card_tones: tuple[str, ...] = ("#E8EAF6", "#C5CAE9", "#9FA8DA", "#5C6BC0", "#3949AB")

    def qcolor(self, name: str) -> QColor:
        return QColor(getattr(self, name))


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    v = value.lstrip("#")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, int(x))) for x in rgb))


def _rgba(hex_color: str, alpha: float) -> str:
    """把 #RRGGBB 转为 #AARRGGBB（Qt 的 QColor/QSS 都支持此格式）。"""
    r, g, b = _hex_to_rgb(hex_color)
    a = max(0, min(255, int(alpha * 255)))
    return f"#{a:02X}{r:02X}{g:02X}{b:02X}"


def _shift(hex_color: str, *, lightness: float, saturation: float | None = None) -> str:
    """在 HSL 空间调整明度/饱和度，返回新十六进制色。"""
    r, g, b = (c / 255 for c in _hex_to_rgb(hex_color))
    h, lum, s = colorsys.rgb_to_hls(r, g, b)
    lum = max(0.0, min(1.0, lum + lightness))
    if saturation is not None:
        s = max(0.0, min(1.0, saturation))
    return _rgb_to_hex(tuple(c * 255 for c in colorsys.hls_to_rgb(h, lum, s)))


def _set_hls(hex_color: str, *, lightness: float, saturation: float) -> str:
    """把颜色改为指定的 HLS 明度/饱和度（保留色相）。"""
    r, g, b = (c / 255 for c in _hex_to_rgb(hex_color))
    h, _l, _s = colorsys.rgb_to_hls(r, g, b)
    return _rgb_to_hex(
        tuple(c * 255 for c in colorsys.hls_to_rgb(h, lightness, saturation))
    )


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
    # 暗色不强行提亮加饱和：固定浅色调（软 primary），避免 yellow/橙
    # 在 OLED 上叠出土黄/琥珀终端色
    primary = (
        _set_hls(base, lightness=0.72, saturation=0.45)
        if dark else base
    )

    if dark:
        surface = "#000000" if oled else "#121212"
        surface_variant = "#1E1E1E" if not oled else "#0A0A0A"
        on_surface = "#FFFFFF"
        on_surface_variant = "#C8C8C8"
        outline = "#49454F"
        # 极低饱和深色容器，避免 #675831 那种土褐
        primary_container = _set_hls(base, lightness=0.22, saturation=0.22)
        secondary = _set_hls(base, lightness=0.62, saturation=0.20)
    else:
        surface = "#FFFFFF"
        surface_variant = "#F5F5F5"
        on_surface = "#1A1A1A"
        on_surface_variant = "#49454F"
        outline = "#79747E"
        primary_container = _shift(base, lightness=0.36, saturation=0.55)
        secondary = _shift(base, lightness=0.22, saturation=0.20)

    on_primary = "#000000" if (dark and oled) else _on_color(primary)

    # 三通道配色：secondary 同色相低饱和，tertiary 互补色相（+150°）
    # 全部从同一个 seed 派生，换主题色时整组联动。
    r, g, b = (c / 255 for c in _hex_to_rgb(base))
    h, _l, _s = colorsys.rgb_to_hls(r, g, b)
    tertiary_hue = (h + 150 / 360.0) % 1.0
    tertiary = _rgb_to_hex(
        tuple(c * 255 for c in colorsys.hls_to_rgb(
            tertiary_hue, 0.62 if dark else 0.48, 0.32
        ))
    )
    # 5 档卡片色：从 primary 派生，低饱和避免花哨
    if dark:
        tone_levels = (0.34, 0.30, 0.26, 0.22, 0.18)
        tones = tuple(_set_hls(base, lightness=lv, saturation=0.28)
                      for lv in tone_levels)
    else:
        tone_levels = (0.92, 0.86, 0.80, 0.72, 0.64)
        tones = tuple(_set_hls(base, lightness=lv, saturation=0.36)
                      for lv in tone_levels)

    return Palette(
        primary=primary,
        on_primary=on_primary,
        primary_container=primary_container,
        secondary=secondary,
        tertiary=tertiary,
        on_tertiary=_on_color(tertiary),
        card_tones=tones,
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
    /* QSS 不支持逗号分隔的 fallback 列表：整串会被当成一个字体名。
       只写单个系统字体名，避免回退到宋体。 */
    font-family: "Microsoft YaHei";
    font-size: {FS_BODY}px;
    color: {p.on_surface};
}}
QMainWindow, QWidget#central {{
    background: {p.surface};
}}
/* 三级按钮：primary 实心 / secondary 描边 / ghost 仅文字 */
QPushButton {{
    background: {p.primary};
    color: {p.on_primary};
    border: none;
    border-radius: {MD_RADIUS}px;
    padding: 9px 24px;
    font-weight: 500;
}}
QPushButton:hover {{ background: {_shift(p.primary, lightness=0.06)}; }}
QPushButton:pressed {{ background: {_shift(p.primary, lightness=-0.06)}; }}
QPushButton:disabled {{
    background: {p.surface_variant};
    color: {p.on_surface_variant};
}}
QPushButton#secondary {{
    background: transparent;
    color: {p.on_surface};
    border: 1px solid {p.outline};
}}
QPushButton#secondary:hover {{
    background: {_rgba(p.primary, 0.22)};
    border-color: {p.primary};
}}
QPushButton#ghost {{
    background: transparent;
    color: {p.primary};
    border: none;
    padding: 9px 12px;
}}
QPushButton#ghost:hover {{ background: {_rgba(p.primary, 0.18)}; }}
QToolButton#ghost-tool {{
    background: transparent;
    color: {p.on_surface_variant};
    border: none;
    padding: 9px 8px;
    font-size: {FS_CAPTION}px;
}}
QToolButton#ghost-tool:hover {{ color: {p.primary}; }}
QToolButton#ghost-tool::menu-indicator {{ image: none; }}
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
    border: 1px solid transparent;
    /* 不用 QSS padding：它会参与布局计算，与 QVBoxLayout 的
       contentsMargins 叠加后把子控件压扁（实测高度只剩 0~3px）。 */
}}
QFrame#card:hover {{ border: 1px solid {p.primary}; }}
/* 文字四级层级：20 主标题 / 15 区块 / 13 正文 / 12 辅助 */
QLabel#title {{ font-size: {FS_TITLE}px; font-weight: 500; color: {p.on_surface}; }}
QLabel#section-title {{ font-size: {FS_SUBTITLE}px; font-weight: 500; color: {p.on_surface}; }}
QLabel#subtitle {{ font-size: {FS_SUBTITLE}px; font-weight: 500; color: {p.on_surface}; }}
QLabel#hint {{ font-size: {FS_CAPTION}px; color: {p.on_surface_variant}; }}
QFrame#divider {{ background: {p.outline}; }}
QLabel#drop-icon {{
    background: {p.primary_container};
    border-radius: 24px;
    padding: 8px;
    margin: 0 0 4px 0;
}}
QWidget#settings-tile {{
    background: transparent;
    border-radius: 10px;
    border: 1px solid transparent;   /* 占位，避免 hover 时尺寸跳动 */
}}
QWidget#settings-tile:hover {{
    background: {_rgba(p.primary, 0.14)};
    border-color: {_rgba(p.primary, 0.28)};
}}
QLabel#success-hint {{
    color: {p.success};
    font-size: {FS_CAPTION}px;
    padding: 2px 0;
}}
QLabel#cap-badge {{
    background: {p.primary_container};
    color: {p.on_surface};
    border-radius: 6px;
    padding: 2px 6px;
    font-size: {FS_CAPTION}px;
}}
QListWidget#rail {{
    background: {p.surface_variant};
    border: none;
    border-radius: {MD_RADIUS}px;
    padding: {CARD_SPACE}px;
}}
QListWidget#rail::item {{
    padding: 8px 10px;
    border-radius: 8px;
    margin: 2px 0;
}}
QListWidget#rail::item:selected {{
    background: {p.primary_container};
    color: {p.primary};
}}
QFrame#nav-indicator {{
    background: {p.primary};
    border-radius: 2px;
    border: none;
}}
/* 设置页左侧分组导航：Kazumi 风格的胶囊选中态 */
QListWidget#settings-nav {{
    background: transparent;
    border: none;
    border-right: 1px solid {p.outline};
    padding: 16px 8px;
}}
QListWidget#settings-nav::item {{
    padding: 10px 12px;
    margin: 2px 0;
    border-radius: 20px;      /* 行高 40 的一半 = 胶囊 */
    color: {p.on_surface_variant};
}}
QListWidget#settings-nav::item:hover {{ background: {p.surface_variant}; }}
QListWidget#settings-nav::item:selected {{
    background: transparent;   /* 胶囊由 CapsuleNavList 自绘并动画 */
    color: {p.primary};
    font-weight: 500;
}}
QWidget#settings-page {{ background: {p.surface}; }}
QToolButton#scheme-button {{
    background: transparent;
    border: 2px solid transparent;
    border-radius: 12px;
    padding: 6px 8px;
    color: {p.on_surface_variant};
    font-size: {FS_CAPTION}px;
}}
QToolButton#scheme-button:hover {{ background: {p.surface_variant}; }}
QToolButton#scheme-button:checked {{
    background: {p.primary_container};
    border: 2px solid {p.primary};
    color: {p.primary};
}}
QPushButton#about-pill {{
    background: {p.surface_variant};
    color: {p.on_surface_variant};
    border: 1px solid {p.outline};
    border-radius: 18px;
    padding: 6px 20px;
    font-size: {FS_CAPTION}px;
}}
QPushButton#about-pill:hover {{
    background: {p.primary_container};
    color: {p.primary};
}}
QPushButton#about-pill:checked {{
    background: {p.primary_container};
    color: {p.primary};
    border: 1px solid {p.primary};
}}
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


def make_scheme_badge(seed: str, size: int = 36, selected: bool = False) -> QIcon:
    """配色方案的双色圆徽章：上半浅色 + 下半主色（Kazumi 风格，自绘）。

    selected 时加一圈主色外环，与 Kazumi 截图的选中态同构。
    """
    from PySide6.QtGui import QBrush, QPen

    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)

    p_light = derive_palette(seed, dark=False)
    p_dark = derive_palette(seed, dark=True)
    r = (size - 2) / 2

    if selected:
        p.setPen(QPen(QColor(p_light.primary), 2))
        p.drawEllipse(0, 0, size - 1, size - 1)

    # 用裁剪画上下双色半圆
    p.setPen(Qt.NoPen)
    p.setClipRect(0, 0, size, size // 2)
    p.setBrush(QBrush(QColor(p_light.card_tones[1])))
    p.drawEllipse(1, 1, int(r * 2), int(r * 2))
    p.setClipping(False)
    p.setClipRect(0, size // 2, size, size - size // 2)
    p.setBrush(QBrush(QColor(p_dark.primary)))
    p.drawEllipse(1, 1, int(r * 2), int(r * 2))
    p.setClipping(False)
    p.end()
    return QIcon(pm)


def make_nav_icons(color: str) -> list[QIcon]:
    """自制 4 个 16×16 单色几何图标：工作台/引擎/历史/设置。

    纯 QPainter 绘制，不依赖任何外部素材（许可边界）。
    """
    c = QColor(color)

    def draw(fn) -> QIcon:
        pm = QPixmap(16, 16)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(c)
        fn(p)
        p.end()
        return QIcon(pm)

    def workbench(p: QPainter):
        p.drawRoundedRect(1, 2, 14, 11, 2, 2)
        p.drawLine(4, 6, 12, 6)
        p.drawLine(4, 9, 9, 9)

    def engines(p: QPainter):
        p.drawEllipse(3, 3, 10, 10)
        p.drawEllipse(6, 6, 4, 4)
        for x, y in ((8, 1), (8, 14), (1, 8), (14, 8)):
            p.drawLine(x, y, x, y + 1)

    def history(p: QPainter):
        p.drawArc(2, 2, 12, 12, 30 * 16, 300 * 16)
        p.drawLine(8, 8, 8, 5)
        p.drawLine(8, 8, 11, 10)

    def settings(p: QPainter):
        p.drawEllipse(6, 6, 4, 4)
        for ang in (0, 90, 180, 270):
            from math import cos, radians, sin
            r = radians(ang)
            x, y = 8 + 6 * cos(r), 8 + 6 * sin(r)
            p.drawEllipse(int(x - 1), int(y - 1), 2, 2)
            p.drawLine(8, 8, int(x), int(y))

    return [draw(workbench), draw(engines), draw(history), draw(settings)]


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
