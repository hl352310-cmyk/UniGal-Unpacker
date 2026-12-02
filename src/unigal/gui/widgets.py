"""GUI 公共组件：统一的内容框架。

四个页面共用 ContentArea，保证内容区最大宽度与居中方式完全一致，
切换页面时视觉重心不跳动。
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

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
