"""工作台页：拖放区 + 文件选择 + 解包配置 + 进度与日志。

保持控件对象名与属性名不变，MainWindow 通过兼容代理暴露它们。
高级选项默认折叠，但控件始终存在（仅 setVisible(False)），
保证 test_gui.py 的直接访问不失效。
"""

from __future__ import annotations

from pathlib import Path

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

from unigal.gui.widgets import ContentArea


def _upload_icon(color: str, size: int = 32) -> QPixmap:
    """上传箭头图标（代码绘制，不用外部素材）。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 24.0
    p.setPen(QPen(QColor(color), max(1.5, 1.6 * s)))
    p.drawLine(int(12 * s), int(20 * s), int(12 * s), int(7 * s))
    p.drawLine(int(12 * s), int(7 * s), int(7 * s), int(12 * s))
    p.drawLine(int(12 * s), int(7 * s), int(17 * s), int(12 * s))
    p.drawRoundedRect(int(4 * s), int(20 * s), int(16 * s), int(2 * s),
                      int(s), int(s))
    p.end()
    return pm


class DropCard(QFrame):
    """带虚线边框的拖放提示卡片；拖入文件时切换高亮态。"""

    def __init__(self, color: str, active_color: str, active_bg: str):
        super().__init__()
        self.setObjectName("dropcard")
        self._border = color
        self._active_color = active_color
        self._active_bg = active_bg
        self._active = False
        self.setMinimumHeight(180)

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(self._active_color if self._active else self._border))
        pen.setStyle(Qt.DashLine)
        pen.setWidth(2 if self._active else 1)
        p.setPen(pen)
        if self._active:
            p.setBrush(QColor(self._active_bg))
            p.drawRoundedRect(1, 1, self.width() - 2, self.height() - 2, 12, 12)
            p.setBrush(Qt.NoBrush)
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
        root.setContentsMargins(0, 0, 0, 0)

        content = ContentArea()
        root.addWidget(content)
        layout = content.body
        layout.setSpacing(16)

        # 页眉：主标题 + 底部分隔线
        page_title = QLabel("解包工作台")
        page_title.setObjectName("title")
        layout.addWidget(page_title)
        line = QFrame()
        line.setObjectName("divider")
        line.setFixedHeight(1)
        layout.addWidget(line)

        # 拖放区
        pal = self.controller.theme.palette(self.controller._app)
        drop = DropCard(pal.outline, pal.primary, pal.primary_container)
        self.drop_card = drop
        drop_lay = QVBoxLayout(drop)
        drop_lay.setAlignment(Qt.AlignCenter)
        drop_lay.setSpacing(8)

        icon = QLabel()
        icon.setPixmap(_upload_icon(pal.primary))
        icon.setObjectName("drop-icon")
        icon.setFixedSize(48, 48)  # 圆形背景只包图标，不拉成横幅
        icon.setAlignment(Qt.AlignCenter)
        drop_lay.addWidget(icon, 0, Qt.AlignCenter)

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
        self.btn_select.setToolTip("打开单个封包或 ZIP / RAR / 7z 压缩包（Ctrl+O）")
        self.btn_select.clicked.connect(self.controller._select_file)
        row1.addWidget(self.btn_select, 1)

        self.btn_folder = QPushButton("选择游戏文件夹")
        self.btn_folder.setObjectName("secondary")
        self.btn_folder.setToolTip("扫描整个文件夹，自动解包其中所有封包")
        self.btn_folder.clicked.connect(self.controller._select_folder)
        row1.addWidget(self.btn_folder, 1)
        drop_lay.addLayout(row1)
        layout.addWidget(drop)

        self.file_label = QLabel("未选择文件")
        self.file_label.setObjectName("hint")
        self.file_label.setAlignment(Qt.AlignCenter)
        self.file_label.setWordWrap(True)
        layout.addWidget(self.file_label)

        # 高级选项（默认折叠，控件仍存在）
        self.advanced = QWidget()
        cfg_lay = QVBoxLayout(self.advanced)
        cfg_lay.setContentsMargins(16, 12, 16, 12)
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
        self.btn_output.setObjectName("ghost")
        self.btn_output.setToolTip("选择输出目录；留空则自动创建")
        self.btn_output.clicked.connect(self.controller._choose_output)
        row2.addWidget(self.btn_output)
        cfg_lay.addLayout(row2)

        self.chk_organize = QCheckBox(
            "自动按资源类型分类到子目录（取消勾选则保留包内原始结构）"
        )
        default_organize = self.controller.settings.value("default_organize", "true")
        self.chk_organize.setChecked(
            str(default_organize).lower() in ("true", "1", "yes")
        )
        cfg_lay.addWidget(self.chk_organize)

        # 最近文件（MRU）
        recent_row = QHBoxLayout()
        recent_row.addWidget(QLabel("最近文件:"))
        self.cmb_recent = QComboBox()
        self.cmb_recent.addItem("最近文件…", None)
        for item in self.controller._recent_files()[:5]:
            self.cmb_recent.addItem(Path(item).name, item)
        self.cmb_recent.currentIndexChanged.connect(self.controller._open_recent)
        recent_row.addWidget(self.cmb_recent, 1)
        cfg_lay.addLayout(recent_row)

        row3 = QHBoxLayout()
        row3.addWidget(QLabel("密钥块:"))
        self.key_label = QLabel("未加载（加密归档需要）")
        self.key_label.setObjectName("hint")
        row3.addWidget(self.key_label, 3)
        self.btn_key = QPushButton("选择…")
        self.btn_key.setObjectName("ghost")
        self.btn_key.setToolTip(
            "加载密钥材料：Cxdec 密钥块（.bin/.dat）、xp3filter.tjs、"
            "HXV4 drip_program.json"
        )
        self.btn_key.clicked.connect(self.controller._choose_key)
        row3.addWidget(self.btn_key)
        cfg_lay.addLayout(row3)

        self.advanced.setVisible(False)

        # 操作行：主按钮（实心，自适应宽度）+ 次按钮（描边）+ 高级选项（幽灵）
        actions = QHBoxLayout()
        self.btn_unpack = QPushButton("开始解包")
        self.btn_unpack.setObjectName("primary")
        self.btn_unpack.setEnabled(False)
        self.btn_unpack.setToolTip("按当前设置解包选中的目标")
        # 解包中按钮文字在「解包中· / ·· / ··· / 」间循环，
        # 固定宽度避免点数变化让右侧「取消」按钮左右跳动。
        # 不用 QFontMetrics 测量：按钮创建时主题字体尚未应用，
        # 测出来比实际渲染窄（实测 104px vs 126px）。
        self.btn_unpack.setFixedWidth(132)
        self.btn_unpack.clicked.connect(self.controller._start_unpack)
        actions.addWidget(self.btn_unpack)

        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.setObjectName("secondary")
        self.btn_cancel.setToolTip("在当前文件处理完成后停止解包")
        self.btn_cancel.clicked.connect(self.controller._cancel_unpack)
        actions.addWidget(self.btn_cancel)

        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText("▸ 高级选项   引擎 · 输出目录 · 密钥块")
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setChecked(False)
        self.advanced_toggle.toggled.connect(self._on_advanced_toggled)
        self.advanced_toggle.setObjectName("ghost-tool")
        self.advanced_toggle.setToolTip(
            "展开引擎指定、输出目录、资源分类与密钥块选项"
        )
        actions.addStretch(1)
        actions.addWidget(self.advanced_toggle)
        layout.addLayout(actions)
        layout.addWidget(self.advanced)

        # 进度条 + 百分比标签（位置由设置项 progress_percent_position 决定）
        progress_row = QHBoxLayout()
        progress_row.setSpacing(8)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)   # 默认走「进度条旁」模式
        progress_row.addWidget(self.progress, 1)
        self.lbl_percent = QLabel("0%")
        self.lbl_percent.setObjectName("hint")
        self.lbl_percent.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_percent.setFixedWidth(44)
        progress_row.addWidget(self.lbl_percent)
        layout.addLayout(progress_row)

        # 日志区包进带标题的卡片
        log_card = QFrame()
        log_card.setObjectName("card")
        log_lay = QVBoxLayout(log_card)
        log_lay.setContentsMargins(12, 10, 12, 10)
        log_lay.setSpacing(8)
        log_title = QLabel("解包日志")
        log_title.setObjectName("section-title")
        log_lay.addWidget(log_title)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(160)
        self.log.setPlaceholderText("解包日志…")
        self.log.setMaximumBlockCount(
            int(self.controller.settings.value("log_max_lines", 500))
        )
        log_lay.addWidget(self.log)
        # 日志卡片吃掉剩余垂直空间，避免下方留大片空白
        layout.addWidget(log_card, 1)

    def _on_advanced_toggled(self, checked: bool):
        self.advanced_toggle.setText(
            ("▾" if checked else "▸") + " 高级选项   引擎 · 输出目录 · 密钥块"
        )
        from PySide6.QtCore import QEasingCurve, QPropertyAnimation

        from unigal.gui.theme import DURATION_SHORT, anim_duration

        duration = anim_duration(DURATION_SHORT, self.controller._app)
        if duration <= 0:
            self.advanced.setVisible(checked)
            return

        if checked:
            self.advanced.setVisible(True)
            # 隐藏状态下 sizeHint().height() 可能为 0，用布局的 sizeHint 兜底
            target = max(
                self.advanced.sizeHint().height(),
                self.advanced.layout().sizeHint().height() if self.advanced.layout() else 0,
                1,
            )
            start = 0
        else:
            start = self.advanced.height()
            target = 0

        # 只动 maximumHeight，不触发布局重算（展开区是独立 QWidget）
        anim = QPropertyAnimation(self.advanced, b"maximumHeight", self.advanced)
        anim.setDuration(duration)
        anim.setStartValue(start)
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        if not checked:
            anim.finished.connect(lambda: self.advanced.setVisible(False))
            anim.finished.connect(lambda: self.advanced.setMaximumHeight(16777215))
        anim.start()

    def append_log(self, text: str) -> None:
        self.log.appendPlainText(text)
