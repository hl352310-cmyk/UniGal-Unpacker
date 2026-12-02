"""GUI 公共组件：统一的内容框架。

四个页面共用 ContentArea，保证内容区最大宽度与居中方式完全一致，
切换页面时视觉重心不跳动。
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout, QSizePolicy, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget,
)

class NoFocusFrameDelegate(QStyledItemDelegate):
    """抹掉焦点实线框 + 绘制悬停高亮。

    QSS 的 ::item:hover 对 QListWidget 不生效（Qt 限制），
    必须在 delegate 的 paint() 里根据 State_MouseOver 自绘底色。
    """

    def __init__(self, parent=None, hover_color: str | None = None,
                 radius: int = 8):
        super().__init__(parent)
        self.hover_color = hover_color
        self.radius = radius

    def paint(self, painter, option, index):
        option.state &= ~QStyle.StateFlag.State_HasFocus

        # 悬停时先画一层圆角底色（选中项不叠加，避免盖住选中态）
        if (option.state & QStyle.StateFlag.State_MouseOver
                and not option.state & QStyle.StateFlag.State_Selected):
            color = self.hover_color
            if color is None:
                color = option.palette.color(
                    option.palette.ColorGroup.Current,
                    option.palette.ColorRole.AlternateBase,
                ).name()
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color))
            rect = option.rect.adjusted(1, 1, -1, -1)
            painter.drawRoundedRect(rect, self.radius, self.radius)
            painter.restore()

        super().paint(painter, option, index)


#: 统一内容区参数（与 P1 审美方案一致）
CONTENT_MAX_WIDTH = 960
PAGE_MARGIN_H = 24
PAGE_MARGIN_V = 24
BLOCK_SPACING = 24


class ContentArea(QWidget):
    """960px 最大宽度、水平居中的内容容器。

    页面把内容 add 到 ``self.body``（一个 QVBoxLayout）即可。
    居中靠两侧 stretch + 动态 minimumWidth：
    只用 stretch 时，sizeHint 小的控件不会被撑开，所以需用
    resizeEvent 锁定宽度（这是 Qt 布局的一个已知坑）。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("content-area")

        outer = QHBoxLayout(self)
        outer.setContentsMargins(PAGE_MARGIN_H, PAGE_MARGIN_V,
                                 PAGE_MARGIN_H, PAGE_MARGIN_V)
        outer.setSpacing(0)

        self.inner = QWidget()
        self.inner.setObjectName("content-inner")
        self.inner.setMaximumWidth(CONTENT_MAX_WIDTH)
        # 垂直必须 Expanding：outer 是 QHBoxLayout，它只管水平伸展，
        # 若 inner 垂直方向是 Preferred，长页面（如设置页）的子控件
        # 会被布局器压扁到只有几像素高。
        self.inner.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.body = QVBoxLayout(self.inner)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(BLOCK_SPACING)

        outer.addStretch(1)
        outer.addWidget(self.inner)
        outer.addStretch(1)

    def resizeEvent(self, event):
        available = self.width() - 2 * PAGE_MARGIN_H
        self.inner.setMinimumWidth(
            min(CONTENT_MAX_WIDTH, max(320, available))
        )
        super().resizeEvent(event)
