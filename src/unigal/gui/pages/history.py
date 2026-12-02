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

from unigal.gui.widgets import ContentArea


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
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        content = ContentArea()
        root.addWidget(content)

        # 空状态卡片在内容区中垂直居中
        layout = content.body
        layout.addStretch(1)

        card = QFrame()
        card.setObjectName("card")
        card.setFixedSize(400, 220)
        lay = QVBoxLayout(card)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignCenter)
        lay.setContentsMargins(24, 24, 24, 24)

        from unigal.gui.theme import derive_palette
        color = derive_palette("indigo", dark=False).primary
        icon = QLabel()
        icon.setPixmap(_clock_icon(color))
        icon.setAlignment(Qt.AlignCenter)
        lay.addWidget(icon)

        title = QLabel("还没有解包记录")
        title.setObjectName("section-title")
        title.setAlignment(Qt.AlignCenter)
        lay.addWidget(title)

        hint = QLabel("完成一次解包后，这里会显示文件路径、引擎和文件数")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(hint)

        btn = QPushButton("去工作台")
        btn.setObjectName("primary")
        btn.clicked.connect(self._go_workbench)
        lay.addWidget(btn, 0, Qt.AlignCenter)

        center = QHBoxLayout()
        center.addStretch(1)
        center.addWidget(card)
        center.addStretch(1)
        layout.addLayout(center)
        layout.addStretch(1)

    def _go_workbench(self):
        if self.controller is not None:
            self.controller.nav.setCurrentRow(0)
