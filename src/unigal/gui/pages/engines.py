"""引擎页：从注册表动态生成能力卡片。"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from unigal import default_registry
from unigal.core.engine import Capability
from unigal.gui.theme import derive_palette
from unigal.gui.widgets import ContentArea


class EnginesPage(QWidget):
    def __init__(self, controller=None):
        super().__init__()
        self.controller = controller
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
        stat.setObjectName("engine-stat")
        if self.controller is not None:
            p = self.controller.theme.palette(self.controller._app)
            stat.setStyleSheet(
                f"background: {p.tertiary}; color: #FFFFFF; "
                "border-radius: 8px; padding: 6px 12px;"
            )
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

    def showEvent(self, event):
        """首次显示时卡片错峰淡入（每张延迟 20ms，总共 260ms）。"""
        super().showEvent(event)
        if getattr(self, "_intro_played", False) or not self._cards:
            return
        from unigal.gui.theme import DURATION_SHORT, anim_duration
        app = self.controller._app if self.controller else None
        duration = anim_duration(DURATION_SHORT, app)
        if duration <= 0:
            self._intro_played = True
            return
        self._intro_played = True
        for i, card in enumerate(self._cards):
            effect = QGraphicsOpacityEffect(card)
            effect.setOpacity(0.0)
            card.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", card)
            anim.setDuration(duration)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            # 用 QTimer 错峰启动
            from PySide6.QtCore import QTimer
            QTimer.singleShot(
                i * 20,
                lambda a=anim, c=card: (
                    a.start(),
                    a.finished.connect(lambda: c.setGraphicsEffect(None)),
                ),
            )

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

    def _badge_color(self, engine_id: str) -> str:
        """用当前主题的 5 档卡片色，按 engine_id 稳定分配（换主题色联动）。"""
        if self.controller is not None:
            tones = self.controller.theme.palette(self.controller._app).card_tones
        else:
            tones = derive_palette("indigo", dark=False).card_tones
        idx = sum(ord(c) for c in engine_id) % len(tones)
        return tones[idx]

    def refresh_theme(self) -> None:
        """主题变更后刷新卡片色块与统计条。"""
        for i, card in enumerate(self._cards):
            badge = card.findChild(QLabel, "engine-badge")
            if badge is not None:
                adapter = sorted(default_registry().all(), key=lambda a: a.engine_id)[i]
                badge.setStyleSheet(
                    f"background: {self._badge_color(adapter.engine_id)}; "
                    "color: #FFFFFF; border-radius: 8px; "
                    "font-size: 13px; font-weight: 500;"
                )
        if self.controller is not None:
            p = self.controller.theme.palette(self.controller._app)
            stat = self.findChild(QLabel, "engine-stat")
            if stat is not None:
                stat.setStyleSheet(
                    f"background: {p.tertiary}; color: #FFFFFF; "
                    "border-radius: 8px; padding: 6px 12px;"
                )
