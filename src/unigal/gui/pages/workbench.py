"""工作台页：拖放区 + 文件选择 + 解包配置 + 进度与日志。

保持控件对象名与属性名不变，MainWindow 通过兼容代理暴露它们。
高级选项默认折叠，但控件始终存在（仅 setVisible(False)），
保证 test_gui.py 的直接访问不失效。
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


def _upload_icon(color: str) -> QPixmap:
    """24×24 上传箭头图标（代码绘制，不用外部素材）。"""
    pm = QPixmap(24, 24)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor(color))
    p.drawLine(12, 20, 12, 6)
    p.drawLine(12, 6, 7, 11)
    p.drawLine(12, 6, 17, 11)
    p.drawRoundedRect(3, 21, 18, 2, 1, 1)
    p.end()
    return pm


class DropCard(QFrame):
    """带虚线边框的拖放提示卡片。"""

    def __init__(self, color: str):
        super().__init__()
        self.setObjectName("dropcard")
        self._border = color
        self.setMinimumHeight(160)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(self._border))
        pen.setStyle(Qt.DashLine)
        pen.setWidth(1)
        p.setPen(pen)
        p.drawRoundedRect(1, 1, self.width() - 2, self.height() - 2, 12, 12)
        p.end()
        super().paintEvent(event)


class WorkbenchPage(QWidget):
    """解包主界面。所有控件都挂在本页上，由 MainWindow 驱动。"""

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setObjectName("workbench")
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # 内容区最大宽度 1000 居中。
        # 注意：不能对 inner 用 addWidget(..., Qt.AlignHCenter)——
        # 该对齐标志会覆盖 Expanding 策略，让内容按 sizeHint 收缩成窄条。
        from PySide6.QtWidgets import QSizePolicy
        centered = QHBoxLayout()
        inner = QWidget()
        inner.setMaximumWidth(1000)
        inner.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        centered.addStretch(1)
        centered.addWidget(inner)  # 不带 stretch factor，靠 Expanding 吃满到上限
        centered.addStretch(1)
        root.addLayout(centered, 1)
        self.inner = inner

        title = QLabel("解包工作台")
        title.setObjectName("subtitle")
        layout.addWidget(title)

        # 拖放区
        pal = self.controller.theme.palette(self.controller._app)
        drop = DropCard(pal.outline)
        drop_lay = QVBoxLayout(drop)
        drop_lay.setAlignment(Qt.AlignCenter)
        drop_lay.setSpacing(6)

        icon = QLabel()
        icon.setPixmap(_upload_icon(pal.on_surface_variant))
        icon.setAlignment(Qt.AlignCenter)
        drop_lay.addWidget(icon)

        hint = QLabel("把文件拖到这里")
        hint.setObjectName("subtitle")
        hint.setAlignment(Qt.AlignCenter)
        drop_lay.addWidget(hint)

        sub = QLabel("支持封包文件、游戏文件夹或 ZIP / RAR / 7z 压缩包")
        sub.setObjectName("hint")
        sub.setAlignment(Qt.AlignCenter)
        drop_lay.addWidget(sub)

        row1 = QHBoxLayout()
        self.btn_select = QPushButton("选择封包 / 压缩包")
        self.btn_select.setObjectName("secondary")
        self.btn_select.clicked.connect(self.controller._select_file)
        row1.addWidget(self.btn_select, 2)

        self.btn_folder = QPushButton("选择游戏文件夹")
        self.btn_folder.setObjectName("secondary")
        self.btn_folder.clicked.connect(self.controller._select_folder)
        row1.addWidget(self.btn_folder, 2)
        drop_lay.addLayout(row1)
        layout.addWidget(drop)

        self.file_label = QLabel("未选择文件")
        self.file_label.setObjectName("hint")
        self.file_label.setAlignment(Qt.AlignCenter)
        self.file_label.setWordWrap(True)
        layout.addWidget(self.file_label)

        # 高级选项（默认折叠，控件仍存在）
        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText("▸ 高级选项   引擎 · 输出目录 · 密钥块")
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setChecked(False)
        self.advanced_toggle.toggled.connect(self._on_advanced_toggled)
        layout.addWidget(self.advanced_toggle)

        self.advanced = QWidget()
        cfg_lay = QVBoxLayout(self.advanced)
        cfg_lay.setContentsMargins(12, 8, 12, 8)
        cfg_lay.setSpacing(8)

        row_engine = QHBoxLayout()
        row_engine.addWidget(QLabel("引擎:"))
        self.cmb_engine = QComboBox()
        self.cmb_engine.addItem("自动识别", None)
        for a in self.controller.orchestrator.registry.all():
            self.cmb_engine.addItem(f"{a.display_name} ({a.engine_id})", a.engine_id)
        self.cmb_engine.currentIndexChanged.connect(
            self.controller._on_engine_changed
        )
        row_engine.addWidget(self.cmb_engine, 1)
        cfg_lay.addLayout(row_engine)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("输出目录:"))
        self.edit_output = QLineEdit()
        self.edit_output.setPlaceholderText(
            "留空则在封包同目录创建 <名称>_unpacked"
        )
        row2.addWidget(self.edit_output, 3)
        self.btn_output = QPushButton("浏览")
        self.btn_output.setObjectName("secondary")
        self.btn_output.clicked.connect(self.controller._choose_output)
        row2.addWidget(self.btn_output, 1)
        cfg_lay.addLayout(row2)

        self.chk_organize = QCheckBox(
            "自动按资源类型分类到子目录（取消勾选则保留包内原始结构）"
        )
        self.chk_organize.setChecked(True)
        cfg_lay.addWidget(self.chk_organize)

        row3 = QHBoxLayout()
        row3.addWidget(QLabel("密钥块:"))
        self.key_label = QLabel("未加载（仅 Cxdec 加密归档需要）")
        self.key_label.setObjectName("hint")
        row3.addWidget(self.key_label, 3)
        self.btn_key = QPushButton("选择…")
        self.btn_key.setObjectName("secondary")
        self.btn_key.clicked.connect(self.controller._choose_key)
        row3.addWidget(self.btn_key, 1)
        cfg_lay.addLayout(row3)

        self.advanced.setVisible(False)
        layout.addWidget(self.advanced)

        # 开始解包：唯一实心主色按钮
        self.btn_unpack = QPushButton("开始解包")
        self.btn_unpack.setEnabled(False)
        self.btn_unpack.clicked.connect(self.controller._start_unpack)
        layout.addWidget(self.btn_unpack)

        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.setObjectName("secondary")
        self.btn_cancel.clicked.connect(self.controller._cancel_unpack)
        layout.addWidget(self.btn_cancel)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(140)
        self.log.setPlaceholderText("解包日志…")
        layout.addWidget(self.log)

        # P2 任务队列区预留
        self.queue_placeholder = QLabel("任务队列将在后续版本开放")
        self.queue_placeholder.setObjectName("hint")
        self.queue_placeholder.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.queue_placeholder, 1)
        layout.addStretch(1)

    def _on_advanced_toggled(self, checked: bool):
        self.advanced.setVisible(checked)
        self.advanced_toggle.setText(
            ("▾" if checked else "▸") + " 高级选项   引擎 · 输出目录 · 密钥块"
        )

    def append_log(self, text: str) -> None:
        self.log.appendPlainText(text)

    def resizeEvent(self, event):
        # inner 的 sizeHint 偏小，QHBox 的 stretch 不会把它撑到上限。
        # 用 minimumWidth 动态锁定：窗口够宽时取 1000，窄窗口留 40px 边距。
        if hasattr(self, "inner"):
            self.inner.setMinimumWidth(min(1000, max(320, self.width() - 40)))
        super().resizeEvent(event)

