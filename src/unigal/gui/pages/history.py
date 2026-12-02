"""历史页：展示已完成的解包记录（QSettings 持久化）。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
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

    # -- 构建 ------------------------------------------------------

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        content = ContentArea()
        root.addWidget(content)
        body = content.body

        # 标题行 + 清空按钮
        header = QHBoxLayout()
        title = QLabel("解包历史")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch(1)
        self.btn_clear = QPushButton("清空记录")
        self.btn_clear.setObjectName("ghost")
        self.btn_clear.clicked.connect(self._clear_history)
        header.addWidget(self.btn_clear)
        body.addLayout(header)

        hint = QLabel("最近 50 次解包；点击「打开目录」查看输出文件")
        hint.setObjectName("hint")
        body.addWidget(hint)

        # 空状态卡片
        self.empty_card = QFrame()
        self.empty_card.setObjectName("card")
        self.empty_card.setFixedSize(400, 220)
        lay = QVBoxLayout(self.empty_card)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignCenter)
        lay.setContentsMargins(24, 24, 24, 24)

        from unigal.gui.theme import derive_palette
        color = derive_palette("indigo", dark=False).primary
        icon = QLabel()
        icon.setPixmap(_clock_icon(color))
        icon.setAlignment(Qt.AlignCenter)
        lay.addWidget(icon)

        t = QLabel("还没有解包记录")
        t.setObjectName("section-title")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)

        h = QLabel("完成一次解包后，这里会显示文件路径、引擎和文件数")
        h.setObjectName("hint")
        h.setWordWrap(True)
        h.setAlignment(Qt.AlignCenter)
        lay.addWidget(h)

        btn = QPushButton("去工作台")
        btn.setObjectName("primary")
        btn.clicked.connect(self._go_workbench)
        lay.addWidget(btn, 0, Qt.AlignCenter)

        center = QHBoxLayout()
        center.addStretch(1)
        center.addWidget(self.empty_card)
        center.addStretch(1)
        body.addLayout(center)

        # 记录列表（滚动区）
        self.scroll = QScrollArea()
        self.scroll.setObjectName("history-scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(10)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.list_widget)
        body.addWidget(self.scroll, 1)

        self.refresh()

    # -- 数据 ------------------------------------------------------

    def refresh(self):
        """从 controller 重新读取历史并渲染。"""
        records = []
        if self.controller is not None:
            loader = getattr(self.controller, "_load_history", None)
            if loader is not None:
                records = loader()

        self._clear_list()
        self.empty_card.setVisible(not records)
        self.scroll.setVisible(bool(records))
        self.btn_clear.setEnabled(bool(records))
        for rec in records[:50]:
            self.list_layout.insertWidget(
                self.list_layout.count() - 1, self._make_card(rec)
            )

    def _clear_list(self):
        while self.list_layout.count() > 1:  # 保留尾部 stretch
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _make_card(self, rec: dict) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)

        info = QVBoxLayout()
        info.setSpacing(3)

        title = QLabel(Path(rec.get("source", "")).name or "（未知来源）")
        title.setObjectName("section-title")
        info.addWidget(title)

        meta = QLabel(
            f"{rec.get('time', '')}  ·  {rec.get('engine', '')}  ·  "
            f"{rec.get('files', 0)} 个文件"
        )
        meta.setObjectName("hint")
        info.addWidget(meta)

        output = QLabel(str(rec.get("output", "")))
        output.setObjectName("hint")
        output.setWordWrap(True)
        info.addWidget(output)
        row.addLayout(info, 1)

        btn = QPushButton("打开目录")
        btn.setObjectName("secondary")
        btn.clicked.connect(lambda: self._open_output(rec))
        row.addWidget(btn, 0, Qt.AlignRight)
        return card

    def _open_output(self, rec: dict):
        path = Path(str(rec.get("output", "")))
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _clear_history(self):
        if self.controller is not None:
            self.controller.settings.setValue("unpack_history", "[]")
        self.refresh()

    def _go_workbench(self):
        if self.controller is not None:
            self.controller.nav.setCurrentRow(0)
