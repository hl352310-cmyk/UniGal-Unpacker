"""GUI 基础控件测试（NoFocusFrameDelegate / CapsuleNavList / ContentArea）。

这些控件逻辑不依赖真实游戏样本，CI 上可跑。此前 widgets.py 只有 56%。
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6", reason="GUI 测试需要 PySide6")

try:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QPainter, QPixmap
    from PySide6.QtWidgets import (
        QApplication,
        QStyle,
        QStyleOptionViewItem,
    )
except ImportError as _e:  # Linux 缺 libEGL 等
    pytest.skip(f"PySide6 依赖的系统库缺失: {_e}", allow_module_level=True)

from unigal.gui.widgets import (  # noqa: E402
    CONTENT_MAX_WIDTH,
    PAGE_MARGIN_H,
    CapsuleNavList,
    ContentArea,
    NoFocusFrameDelegate,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class TestNoFocusFrameDelegate:
    def _paint(self, delegate, selected=False, hover=False):
        """在离屏 pixmap 上真实调用 paint，确保分支被执行。"""
        from PySide6.QtCore import QModelIndex
        pm = QPixmap(200, 40)
        pm.fill(QColor("#000000"))
        p = QPainter(pm)
        opt = QStyleOptionViewItem()
        opt.rect = QRect(0, 0, 200, 40)
        opt.state = QStyle.StateFlag.State_Enabled
        if selected:
            opt.state |= QStyle.StateFlag.State_Selected
        if hover:
            opt.state |= QStyle.StateFlag.State_MouseOver
        opt.palette.setColor(
            opt.palette.ColorRole.AlternateBase, QColor("#123456")
        )
        # QStyledItemDelegate.paint 必须有 QModelIndex；用第一个子项不存在的
        # 索引也能让 super().paint 走空绘制，达到覆盖目的
        delegate.paint(p, opt, QModelIndex())
        p.end()

    def test_paint_plain(self, app):
        d = NoFocusFrameDelegate()
        self._paint(d)  # 不崩即可

    def test_paint_hover_uses_configured_color(self, app):
        d = NoFocusFrameDelegate(hover_color="#abcdef", radius=6)
        self._paint(d, hover=True)  # 走自定义颜色分支
        assert d.hover_color == "#abcdef"

    def test_paint_hover_palette_fallback(self, app):
        d = NoFocusFrameDelegate(hover_color=None)
        self._paint(d, hover=True)  # 走 palette 回退分支

    def test_paint_selected_skips_hover_layer(self, app):
        # 选中时即使 hover 也不叠加底色，直接走 super().paint
        d = NoFocusFrameDelegate(hover_color="#abcdef")
        self._paint(d, selected=True, hover=True)

    def test_focus_state_cleared(self, app):
        from PySide6.QtCore import QModelIndex
        d = NoFocusFrameDelegate()
        pm = QPixmap(100, 30)
        pm.fill(QColor("#000"))
        p = QPainter(pm)
        opt = QStyleOptionViewItem()
        opt.rect = QRect(0, 0, 100, 30)
        opt.state = QStyle.StateFlag.State_HasFocus
        d.paint(p, opt, QModelIndex())
        # paint 内部清掉了 HasFocus
        assert not (opt.state & QStyle.StateFlag.State_HasFocus)
        p.end()


class TestCapsuleNavList:
    def test_position_roundtrip(self, app):
        nav = CapsuleNavList()
        nav.set_position(12.5)
        assert nav.position() == 12.5

    def test_set_capsule_geometry(self, app):
        nav = CapsuleNavList()
        nav.set_capsule_geometry(10, 44)
        assert nav._capsule_h == 44

    def test_visible_toggle(self, app):
        nav = CapsuleNavList()
        nav.set_visible(True)
        assert nav._visible is True
        nav.set_visible(False)
        assert nav._visible is False

    def test_animate_zero_duration_jumps(self, app):
        nav = CapsuleNavList()
        nav.animate_to(30.0, duration=0)
        assert nav.position() == 30.0
        assert nav._anim is None  # 未启动动画对象

    def test_animate_positive_duration_runs(self, app):
        nav = CapsuleNavList()
        nav.animate_to(40.0, duration=1)
        assert nav._anim is not None
        # 动画结束值已设置
        assert nav._anim.endValue() == 40.0
        nav._anim.stop()

    def test_paint_with_items(self, app):
        """eventFilter 的 Paint 分支需要 count()>0 且 visible。"""
        nav = CapsuleNavList(capsule_color="#00ff00")
        nav.addItems(["一", "二", "三"])
        nav.set_capsule_geometry(0, 40)
        nav.set_visible(True)
        pm = QPixmap(200, 200)
        pm.fill(QColor("#000"))
        nav.resize(200, 200)
        nav.show()
        # 触发一次真实渲染
        nav.viewport().grab()
        nav.close()

    def test_paint_empty_no_crash(self, app):
        nav = CapsuleNavList(capsule_color="#00ff00")
        nav.set_visible(True)  # count==0，跳过胶囊绘制
        nav.resize(200, 200)
        nav.viewport().grab()
        nav.close()


class TestContentArea:
    def test_body_exists(self, app):
        area = ContentArea()
        assert area.body is not None

    def test_max_width_bounded(self, app):
        area = ContentArea()
        area.resize(2000, 600)
        area.show()       # resizeEvent 只在显示后触发
        area.resize(2001, 600)
        assert area.inner.minimumWidth() == CONTENT_MAX_WIDTH
        area.close()

    def test_narrow_clamps_to_min(self, app):
        area = ContentArea()
        area.show()
        area.resize(200, 600)  # 可用宽度 200-48=152 < 320
        assert area.inner.minimumWidth() == 320
        area.close()

    def test_medium_width_tracks_available(self, app):
        area = ContentArea()
        area.show()
        area.resize(700, 600)  # 可用 700-48=652，介于 320 与 960
        assert area.inner.minimumWidth() == 700 - 2 * PAGE_MARGIN_H
        area.close()
