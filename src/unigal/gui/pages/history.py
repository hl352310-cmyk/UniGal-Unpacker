"""历史页：居中的空状态卡片（P1 不做持久化，P2 接入）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def _clock_icon(color: str) -> QPixmap:
    """48×48 简约时钟图标（代码绘制）。"""
    pm = QPixmap(48, 48)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor(color))
    p.drawEllipse(4, 4, 40, 40)
    p.drawLine(24, 24, 24, 13)
    p.drawLine(24, 24, 33, 28)
    p.end()
    return pm


class HistoryPage(QWidget):
    def __init__(self, controller=None):
        super().__init__()
        self.controller = controller
        self.setObjectName("history")
        self._build()

    def _build(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)

        card = QFrame()
        card.setObjectName("card")
        card.setMaximumWidth(460)
        lay = QVBoxLayout(card)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignCenter)

        from unigal.gui.theme import derive_palette
        color = derive_palette("indigo", dark=False).outline
        icon = QLabel()
        icon.setPixmap(_clock_icon(color))
        icon.setAlignment(Qt.AlignCenter)
        lay.addWidget(icon)

        title = QLabel("还没有解包记录")
        title.setObjectName("subtitle")
        title.setAlignment(Qt.AlignCenter)
        lay.addWidget(title)

        hint = QLabel(
            "完成一次解包后，这里会显示文件路径、引擎和文件数"
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(hint)

        btn = QPushButton("去工作台")
        btn.setObjectName("secondary")
        btn.clicked.connect(self._go_workbench)
        lay.addWidget(btn, 0, Qt.AlignCenter)

        root.addWidget(card, 0, Qt.AlignCenter)

    def _go_workbench(self):
        if self.controller is not None:
            self.controller.nav.setCurrentRow(0)
