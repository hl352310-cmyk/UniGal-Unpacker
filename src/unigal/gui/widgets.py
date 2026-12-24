"""GUI 公共组件：统一的内容框架。

四个页面共用 ContentArea，保证内容区最大宽度与居中方式完全一致，
切换页面时视觉重心不跳动。
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QRectF,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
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


class CapsuleNavList(QListWidget):
    """带滑动胶囊选中态的列表。

    用事件过滤器在 viewport 的 Paint 事件里先画胶囊（item 文字之前），
    这样胶囊在底层、文字在上层，且不受 delegate 的 item rect 裁剪。
    QSS 的 ::item:selected 背景须设为 transparent，否则双重底色。
    """

    def __init__(self, parent=None, capsule_color: str = "", radius: int = 20):
        super().__init__(parent)
        self.capsule_color = capsule_color
        self.radius = radius
        self._capsule_y = 0.0
        self._capsule_h = 40.0
        self._visible = False
        self._anim = None
        self.viewport().installEventFilter(self)

    def set_capsule_geometry(self, y: float, h: float) -> None:
        self._capsule_h = h

    def set_position(self, y: float) -> None:
        self._capsule_y = float(y)
        self.viewport().update()

    def position(self) -> float:
        return self._capsule_y

    def set_visible(self, visible: bool) -> None:
        self._visible = visible
        self.viewport().update()

    def animate_to(self, target_y: float, duration: int) -> None:
        if duration <= 0:
            self.set_position(target_y)
            return
        if self._anim is None:
            self._anim = QVariantAnimation(self)
            self._anim.setEasingCurve(QEasingCurve.OutCubic)
            self._anim.valueChanged.connect(self.set_position)
        self._anim.stop()
        self._anim.setDuration(duration)
        self._anim.setStartValue(self._capsule_y)
        self._anim.setEndValue(float(target_y))
        self._anim.start()

    def eventFilter(self, obj, event):
        if obj is self.viewport() and event.type() == QEvent.Paint:
            if self._visible and self.count() > 0:
                rect = self.visualItemRect(self.item(0))
                painter = QPainter(obj)
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(self.capsule_color))
                capsule = QRectF(
                    1, self._capsule_y + 1,
                    rect.width() - 2, self._capsule_h - 2,
                )
                painter.drawRoundedRect(capsule, self.radius, self.radius)
                painter.end()
        return super().eventFilter(obj, event)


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
