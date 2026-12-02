"""引擎页：从注册表动态生成能力卡片。"""

from __future__ import annotations

import colorsys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from unigal import default_registry
from unigal.core.engine import Capability
from unigal.gui.theme import SEEDS, derive_palette
from unigal.gui.widgets import ContentArea


class EnginesPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("engines")
        self._cards = []
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        content = ContentArea()
        root.addWidget(content)

        layout = content.body
        layout.setSpacing(16)

        title = QLabel("已注册引擎")
        title.setObjectName("title")
        layout.addWidget(title)

        adapters = sorted(default_registry().all(), key=lambda a: a.engine_id)
        stat = QLabel(f"{len(adapters)} 个引擎 · 全部扩展名自动识别")
        stat.setObjectName("hint")
        layout.addWidget(stat)

        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        layout.addLayout(self.grid, 1)

        for adapter in adapters:
            self._cards.append(self._card(adapter))
        self._relayout()

    def resizeEvent(self, event):
        self._relayout()
        super().resizeEvent(event)

    def _relayout(self):
        cols = 3 if self.width() >= 1000 else 2
        for i, card in enumerate(self._cards):
            self.grid.addWidget(card, i // cols, i % cols)

    def _card(self, adapter) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        card.setMinimumHeight(104)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        # 顶部：32×32 圆角色块（首字母）+ 引擎名
        head = QHBoxLayout()
        badge = QLabel(self._initial(adapter))
        badge.setFixedSize(32, 32)
        badge.setAlignment(Qt.AlignCenter)
        badge.setObjectName("engine-badge")
        badge.setStyleSheet(
            f"background: {self._badge_color(adapter.engine_id)}; "
            "color: #FFFFFF; border-radius: 8px; "
            "font-size: 13px; font-weight: 500;"
        )
        head.addWidget(badge)

        name = QLabel(adapter.display_name)
        name.setObjectName("section-title")
        head.addWidget(name, 1)
        lay.addLayout(head)

        # 能力徽章行
        caps = []
        if adapter.supports(Capability.ENCRYPTION):
            caps.append("加密")
        if adapter.supports(Capability.SELECTIVE_EXTRACTION):
            caps.append("可选提取")
        if adapter.supports(Capability.LAYER_COMPOSITING):
            caps.append("图层合成")
        badges = QHBoxLayout()
        for text in caps or ["基础解包"]:
            b = QLabel(text)
            b.setObjectName("cap-badge")
            badges.addWidget(b)
        badges.addStretch(1)
        lay.addLayout(badges)

        # 扩展名与 ID（hint 12px 灰，弱化）
        ext_label = QLabel("扩展名: " + " ".join(adapter.extensions))
        id_label = QLabel(f"ID: {adapter.engine_id}")
        ext_label.setObjectName("hint")
        id_label.setObjectName("hint")
        lay.addWidget(ext_label)
        lay.addWidget(id_label)
        return card

    @staticmethod
    def _initial(adapter) -> str:
        name = adapter.engine_id
        if "-" in name:
            return "".join(seg[0] for seg in name.split("-")[:2]).upper()
        return name[:2].upper()

    @staticmethod
    def _badge_color(engine_id: str) -> str:
        """同色系：靛蓝主色的 5 个明度档，按 engine_id 稳定分配。"""
        base = derive_palette("indigo", dark=False).primary
        r, g, b = (c / 255 for c in (
            int(base[1:3], 16), int(base[3:5], 16), int(base[5:7], 16)
        ))
        h, _l, s = colorsys.rgb_to_hls(r, g, b)
        shades = (0.42, 0.48, 0.54, 0.60, 0.66)
        idx = sum(ord(c) for c in engine_id) % len(shades)
        rr, gg, bb = colorsys.hls_to_rgb(h, shades[idx], s)
        return "#{:02X}{:02X}{:02X}".format(
            int(rr * 255), int(gg * 255), int(bb * 255)
        )
