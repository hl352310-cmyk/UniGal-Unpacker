"""引擎页：从注册表动态生成能力卡片。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from unigal import default_registry
from unigal.core.engine import Capability
from unigal.gui.theme import SEEDS, derive_palette


class EnginesPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("engines")
        self._cards = []
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        title = QLabel("已注册引擎")
        title.setObjectName("subtitle")
        layout.addWidget(title)

        adapters = sorted(default_registry().all(), key=lambda a: a.engine_id)
        stat = QLabel(
            f"{len(adapters)} 个引擎 · 全部扩展名自动识别"
        )
        stat.setObjectName("hint")
        layout.addWidget(stat)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        outer = QVBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()
        inner.setMaximumWidth(1000)
        self.grid = QGridLayout(inner)
        self.grid.setSpacing(12)
        outer.addWidget(inner, 0, Qt.AlignHCenter)
        scroll.setWidget(container)
        layout.addWidget(scroll)

        for adapter in adapters:
            self._cards.append(self._card(adapter))
        self._relayout()

    def resizeEvent(self, event):
        self._relayout()
        super().resizeEvent(event)

    def _relayout(self):
        cols = 3 if self.width() >= 1100 else 2
        for i, card in enumerate(self._cards):
            self.grid.addWidget(card, i // cols, i % cols)

    def _card(self, adapter) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        card.setMinimumHeight(118)

        lay = QVBoxLayout(card)
        lay.setSpacing(6)

        # 顶部：32×32 圆角色块（首字母）+ 引擎名（subtitle 15px/500）
        head = QHBoxLayout()
        badge = QLabel(self._initial(adapter))
        badge.setFixedSize(32, 32)
        badge.setAlignment(Qt.AlignCenter)
        badge.setObjectName("engine-badge")
        # 用不同 seed 的派生色做视觉锚点（确定性的：按 engine_id 哈希）
        color = self._badge_color(adapter.engine_id)
        badge.setStyleSheet(
            f"background: {color}; color: #FFFFFF; border-radius: 8px; "
            "font-size: 13px; font-weight: 500;"
        )
        head.addWidget(badge)

        name = QLabel(adapter.display_name)
        name.setObjectName("subtitle")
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

        # 扩展名与 ID（hint 12px 灰）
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
        keys = list(SEEDS)
        idx = sum(ord(c) for c in engine_id) % len(keys)
        # 都用中等明度版本，保证白字可读
        return derive_palette(keys[idx], dark=False).primary
