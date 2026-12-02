"""历史页：展示最近的解包记录（P1 占位，P2 接入持久化）。"""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class HistoryPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("history")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)

        title = QLabel("解包历史")
        title.setObjectName("title")
        layout.addWidget(title)

        hint = QLabel("历史记录功能将在后续版本开放。")
        hint.setObjectName("hint")
        layout.addWidget(hint)
        layout.addStretch(1)
