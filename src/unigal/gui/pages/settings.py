"""设置页：外观 / 解包 / 界面 / 性能 / 存储与日志 / 关于。

参照 Kazumi 的分类组织方式，但每一选项都接到真实行为：
- 解包项 → UnpackWorker 参数
- 界面项 → MainWindow 启动时与 closeEvent
- 性能项 → 只读展示可选加速依赖状态
"""

from __future__ import annotations

import importlib.util

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QSizePolicy
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from unigal.gui.theme import SEED_LABELS, SEEDS
from unigal.gui.widgets import CapsuleNavList, NoFocusFrameDelegate


def _read_bool(settings, key: str, default: bool = True) -> bool:
    """QSettings 跨版本可能返回 bool 或字符串，统一读取。"""
    value = settings.value(key, default)
    if isinstance(value, bool):
        return value
    return str(value).lower() in ("true", "1", "yes")


def _acceleration_status() -> tuple[str, str]:
    """只读展示可选加速依赖是否安装。"""
    numpy_ok = importlib.util.find_spec("numpy") is not None
    numba_ok = importlib.util.find_spec("numba") is not None
    if numpy_ok and numba_ok:
        return "已启用", "numpy + numba 已安装，图像解码使用 JIT 加速"
    if numpy_ok:
        return "部分启用", "仅 numpy 可用；安装 numba 可获得 JIT 加速"
    return "未启用", "未安装可选加速依赖，功能完整但处理速度较慢"


class SettingsPage(QWidget):
    """设置页面，直接读写 MainWindow.settings 与 ThemeManager。"""

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setObjectName("settings")
        self._build()

    #: 分组定义：(导航文字, 方法名, 图标索引)
    GROUPS = [
        ("外观", "_build_appearance", 0),
        ("解包", "_build_unpack", 1),
        ("界面", "_build_interface", 2),
        ("性能", "_build_performance", 3),
        ("存储与日志", "_build_storage", 4),
        ("关于", "_build_about", 5),
    ]

    def _build(self):
        """方案 B：左侧分组导航 + 右侧 QStackedWidget 内容。

        每个分组是独立的 QWidget + QScrollArea，组内的 _build_* 方法
        只接收自己的布局容器，控件对象名与信号保持原样。
        """
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        from unigal.gui.theme import make_nav_icons

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # -- 左侧分组导航 ----------------------------------------
        pal = self.controller.theme.palette(self.controller._app)
        self.group_nav = CapsuleNavList(
            self, capsule_color=pal.primary_container, radius=20
        )
        self.group_nav.setObjectName("settings-nav")
        self.group_nav.setFixedWidth(168)
        icons = make_nav_icons(
            self.controller.theme.palette(self.controller._app).on_surface
        )
        # 导航只显示前 5 组；「关于」改成页面底部的胶囊按钮（Kazumi 风格）
        for label, _method, icon_idx in self.GROUPS[:5]:
            item = QListWidgetItem(icons[icon_idx % len(icons)], label)
            item.setSizeHint(QSize(148, 40))
            self.group_nav.addItem(item)
        self.group_nav.setMouseTracking(True)
        from unigal.gui.theme import _rgba
        self.group_nav.setItemDelegate(
            NoFocusFrameDelegate(
                self.group_nav, _rgba(pal.primary, 0.10), radius=20
            )
        )
        self.group_nav.currentRowChanged.connect(self._on_group_changed)
        root.addWidget(self.group_nav)

        # -- 右侧内容栈 ------------------------------------------
        # 右侧 = 内容栈 + 底部「关于」胶囊按钮（Kazumi 风格）
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)

        self.group_stack = QStackedWidget()
        self.group_stack.setObjectName("settings-stack")
        right.addWidget(self.group_stack, 1)

        about_row = QHBoxLayout()
        about_row.setContentsMargins(0, 8, 0, 16)
        about_row.addStretch(1)
        self.btn_about = QPushButton("关于 UniGal-Unpacker")
        self.btn_about.setObjectName("about-pill")
        self.btn_about.setCheckable(True)
        self.btn_about.clicked.connect(self._show_about_page)
        about_row.addWidget(self.btn_about)
        about_row.addStretch(1)
        right.addLayout(about_row)

        root.addLayout(right, 1)

        settings = self.controller.settings
        for label, method_name, _icon_idx in self.GROUPS:
            page = QWidget()
            page.setObjectName("settings-page")
            outer = QVBoxLayout(page)
            outer.setContentsMargins(0, 0, 0, 0)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            outer.addWidget(scroll)

            # 分栏后右侧已有边界，不再套 ContentArea（避免双重滚动与宽度计算冲突）
            content = QWidget()
            content.setObjectName("settings-content")
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(24, 20, 24, 20)
            content_layout.setSpacing(16)
            scroll.setWidget(content)

            layout = content_layout

            # 组标题作为页内锚点
            page_title = QLabel(label)
            page_title.setObjectName("title")
            layout.addWidget(page_title)

            builder = getattr(self, method_name)
            if method_name == "_build_about":
                builder(layout)
            elif method_name in ("_build_appearance", "_build_performance"):
                builder(layout)
            else:
                builder(layout, settings)
            layout.addStretch(1)

            self.group_stack.addWidget(page)

        self.group_nav.setCurrentRow(0)
        # 首次定位胶囊（延后到布局完成后）；此前不显示，避免闪现在 0 位
        self.group_nav.set_visible(False)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self._init_capsule)

    # -- 外观 ------------------------------------------------------

    def _build_appearance(self, layout):
        appearance = self._section("外观", layout)

        self.cmb_mode = QComboBox()
        self.cmb_mode.addItems(["跟随系统", "浅色", "深色"])
        self.cmb_mode.setCurrentIndex(
            {"system": 0, "light": 1, "dark": 2}.get(
                self.controller.theme.mode, 0
            )
        )
        self.cmb_mode.currentIndexChanged.connect(self._on_appearance_changed)
        appearance.addWidget(self._tile(
            "主题模式", "跟随系统 / 浅色 / 深色", self.cmb_mode
        ))

        # 隐藏的 combo：作为 seed 数据源，供 reset 等既有代码使用
        self.cmb_seed = QComboBox()
        for key in SEEDS:
            self.cmb_seed.addItem(SEED_LABELS.get(key, key), key)
        idx = self.cmb_seed.findData(self.controller.theme.seed)
        if idx >= 0:
            self.cmb_seed.setCurrentIndex(idx)
        self.cmb_seed.currentIndexChanged.connect(self._on_seed_changed)
        self.cmb_seed.setVisible(False)

        # 配色方案：9 个双色圆徽章网格（Kazumi 风格）
        scheme_label = QLabel("配色方案")
        scheme_label.setObjectName("section-title")
        appearance.addWidget(scheme_label)

        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QButtonGroup, QToolButton
        from unigal.gui.theme import make_scheme_badge

        self.scheme_group = QButtonGroup(self)
        self.scheme_group.setExclusive(True)
        from PySide6.QtWidgets import QGridLayout
        grid = QGridLayout()
        grid.setSpacing(6)
        self.scheme_buttons = {}
        current = self.controller.theme.seed
        for i, key in enumerate(SEEDS):
            btn = QToolButton()
            btn.setObjectName("scheme-button")
            btn.setIcon(make_scheme_badge(key, 36, key == current))
            btn.setIconSize(QSize(36, 36))
            btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            btn.setText(SEED_LABELS.get(key, key))
            btn.setCheckable(True)
            btn.setChecked(key == current)
            btn.setProperty("seed", key)
            self.scheme_group.addButton(btn)
            self.scheme_buttons[key] = btn
            grid.addWidget(btn, i // 3, i % 3)
        appearance.addLayout(grid)
        self.scheme_group.buttonClicked.connect(self._on_scheme_clicked)
        # 兼容旧代码引用的 seed_swatch（隐藏）
        self.seed_swatch = QLabel()
        self.seed_swatch.setVisible(False)

        self.chk_oled = QCheckBox()
        self.chk_oled.setChecked(self.controller.theme.oled)
        self.chk_oled.stateChanged.connect(self._on_appearance_changed)
        appearance.addWidget(self._tile(
            "OLED 纯黑",
            "深色模式下使用纯黑背景，可省电并减少发光",
            self.chk_oled,
        ))

        reset_row = QHBoxLayout()
        reset_row.addStretch(1)
        reset = QPushButton("恢复默认外观")
        reset.setObjectName("secondary")
        reset.clicked.connect(self._reset_appearance)
        reset_row.addWidget(reset)
        appearance.addLayout(reset_row)

    # -- 解包 ------------------------------------------------------

    def _build_unpack(self, layout, settings):
        unpack = self._section("解包", layout)

        self.spin_max = QDoubleSpinBox()
        self.spin_max.setRange(0.0, 1024.0)
        self.spin_max.setDecimals(1)
        self.spin_max.setSingleStep(1.0)
        self.spin_max.setSuffix(" GB")
        self.spin_max.setValue(float(settings.value("max_extract_gb", 10.0)))
        self.spin_max.valueChanged.connect(
            lambda v: settings.setValue("max_extract_gb", v)
        )
        unpack.addWidget(self._tile(
            "解压上限", "0 = 不限制（风险自负）；压缩包解压时生效", self.spin_max
        ))

        self.spin_group = QSpinBox()
        self.spin_group.setRange(10, 10000)
        self.spin_group.setSingleStep(50)
        self.spin_group.setValue(int(settings.value("group_threshold", 300)))
        self.spin_group.valueChanged.connect(
            lambda v: settings.setValue("group_threshold", v)
        )
        unpack.addWidget(self._tile(
            "每目录文件上限", "输出分组超过此值则按文件名前缀细分", self.spin_group
        ))

        self.chk_default_organize = QCheckBox()
        self.chk_default_organize.setChecked(
            _read_bool(settings, "default_organize", True)
        )
        self.chk_default_organize.stateChanged.connect(
            lambda: settings.setValue(
                "default_organize", self.chk_default_organize.isChecked()
            )
        )
        unpack.addWidget(self._tile(
            "默认按类型分类",
            "新建解包任务时默认勾选；关闭则保留包内原始结构",
            self.chk_default_organize,
        ))

        self.edit_suffix = QLineEdit(
            str(settings.value("output_suffix", "_unpacked"))
        )
        self.edit_suffix.setPlaceholderText("_unpacked")
        self.edit_suffix.setMaximumWidth(180)
        self.edit_suffix.editingFinished.connect(
            lambda: settings.setValue(
                "output_suffix", self.edit_suffix.text().strip() or "_unpacked"
            )
        )
        unpack.addWidget(self._tile(
            "输出目录后缀", "自动填充输出路径时附加在封包名后", self.edit_suffix
        ))

        self.chk_notify = QCheckBox()
        self.chk_notify.setChecked(_read_bool(settings, "notify_on_complete", True))
        self.chk_notify.stateChanged.connect(
            lambda: settings.setValue(
                "notify_on_complete", self.chk_notify.isChecked()
            )
        )
        unpack.addWidget(self._tile(
            "完成后弹出提示", "关闭后仅在日志区显示结果，不打断操作", self.chk_notify
        ))

        # 以下三项透传给 core（CLI 已有，GUI 新暴露）
        self.chk_report = QCheckBox()
        self.chk_report.setChecked(_read_bool(settings, "write_report", False))
        self.chk_report.stateChanged.connect(
            lambda: settings.setValue("write_report", self.chk_report.isChecked())
        )
        unpack.addWidget(self._tile(
            "写入 JSON 报告",
            "解包后在输出目录生成 unigal-report.json，便于核对文件清单",
            self.chk_report,
        ))

        self.chk_recursive = QCheckBox()
        self.chk_recursive.setChecked(_read_bool(settings, "batch_recursive", True))
        self.chk_recursive.stateChanged.connect(
            lambda: settings.setValue(
                "batch_recursive", self.chk_recursive.isChecked()
            )
        )
        unpack.addWidget(self._tile(
            "批量递归扫描",
            "扫描文件夹时递归子目录；关闭则只处理顶层文件",
            self.chk_recursive,
        ))

        self.chk_verify_magic = QCheckBox()
        self.chk_verify_magic.setChecked(_read_bool(settings, "verify_magic", True))
        self.chk_verify_magic.stateChanged.connect(
            lambda: settings.setValue("verify_magic", self.chk_verify_magic.isChecked())
        )
        unpack.addWidget(self._tile(
            "校验文件魔数",
            "批量识别时读取文件头确认引擎，可避免假扩展名误判",
            self.chk_verify_magic,
        ))

    # -- 界面 ------------------------------------------------------

    def _build_interface(self, layout, settings):
        interface = self._section("界面", layout)

        self.cmb_startup = QComboBox()
        self.cmb_startup.addItems(["工作台", "引擎", "历史", "设置"])
        self.cmb_startup.setCurrentIndex(
            max(0, min(3, int(settings.value("startup_page", 0))))
        )
        self.cmb_startup.currentIndexChanged.connect(
            lambda i: settings.setValue("startup_page", i)
        )
        interface.addWidget(self._tile(
            "启动页面", "下次启动时打开的页面", self.cmb_startup
        ))

        self.chk_geometry = QCheckBox()
        self.chk_geometry.setChecked(
            _read_bool(settings, "remember_geometry", True)
        )
        self.chk_geometry.stateChanged.connect(
            lambda: settings.setValue(
                "remember_geometry", self.chk_geometry.isChecked()
            )
        )
        interface.addWidget(self._tile(
            "记住窗口大小与位置", "下次启动恢复上次的窗口布局", self.chk_geometry
        ))

        self.spin_log_lines = QSpinBox()
        self.spin_log_lines.setRange(50, 5000)
        self.spin_log_lines.setSingleStep(50)
        self.spin_log_lines.setValue(int(settings.value("log_max_lines", 500)))
        self.spin_log_lines.valueChanged.connect(self._on_log_lines_changed)
        interface.addWidget(self._tile(
            "日志保留行数", "超出后自动丢弃旧日志，避免长时间运行占用内存",
            self.spin_log_lines,
        ))

        self.chk_log_scroll = QCheckBox()
        self.chk_log_scroll.setChecked(_read_bool(settings, "log_auto_scroll", True))
        self.chk_log_scroll.stateChanged.connect(
            lambda: settings.setValue(
                "log_auto_scroll", self.chk_log_scroll.isChecked()
            )
        )
        interface.addWidget(self._tile(
            "日志自动滚动",
            "新日志追加时滚到底部；关闭可停在当前位置回看",
            self.chk_log_scroll,
        ))

        self.chk_log_time = QCheckBox()
        self.chk_log_time.setChecked(_read_bool(settings, "log_timestamp", False))
        self.chk_log_time.stateChanged.connect(
            lambda: settings.setValue("log_timestamp", self.chk_log_time.isChecked())
        )
        interface.addWidget(self._tile(
            "日志带时间戳", "每行前显示 HH:MM:SS，便于排查长时间任务",
            self.chk_log_time,
        ))

        self.cmb_percent_pos = QComboBox()
        self.cmb_percent_pos.addItem("进度条旁", "side")
        self.cmb_percent_pos.addItem("不显示", "none")
        saved_pos = str(settings.value("progress_percent_position", "side"))
        idx = self.cmb_percent_pos.findData(saved_pos)
        if idx < 0:   # 旧值（如已移除的 inside）→ 回写默认
            saved_pos = "side"
            settings.setValue("progress_percent_position", saved_pos)
            idx = 0
        self.cmb_percent_pos.setCurrentIndex(idx)
        self.cmb_percent_pos.currentIndexChanged.connect(
            self._on_percent_position_changed
        )
        interface.addWidget(self._tile(
            "进度百分比位置",
            "选择解包进度百分比显示在进度条旁，还是不显示",
            self.cmb_percent_pos,
        ))

    def _on_percent_position_changed(self):
        mode = self.cmb_percent_pos.currentData()
        self.controller.settings.setValue("progress_percent_position", mode)
        # 实时生效：MainWindow 持有同一 settings 引用
        apply = getattr(self.controller, "_apply_percent_position", None)
        if apply is not None:
            apply()

    # -- 性能 ------------------------------------------------------

    def _build_performance(self, layout):
        performance = self._section("性能", layout)

        self.accel_status = QLabel()
        self.accel_status.setObjectName("section-title")
        performance.addWidget(self.accel_status)
        # 检测反馈提示（默认隐藏，点击「重新检测」后短暂显示）
        self.accel_feedback = QLabel()
        self.accel_feedback.setObjectName("success-hint")
        self.accel_feedback.setVisible(False)
        performance.addWidget(self.accel_feedback)
        self.accel_detail = QLabel()
        self.accel_detail.setObjectName("hint")
        self.accel_detail.setWordWrap(True)
        performance.addWidget(self.accel_detail)
        note = QLabel(
            "加速依赖为可选安装，不影响功能正确性；逐像素结果一致。"
        )
        note.setObjectName("hint")
        note.setWordWrap(True)
        performance.addWidget(note)
        self._refresh_accel()

        # 交互：重新检测 + 安装说明
        actions = QHBoxLayout()
        self.btn_recheck = QPushButton("重新检测")
        self.btn_recheck.setObjectName("secondary")
        self.btn_recheck.clicked.connect(self._on_recheck_clicked)
        actions.addWidget(self.btn_recheck)

        btn_help = QPushButton("安装说明")
        btn_help.setObjectName("ghost")
        btn_help.clicked.connect(self._show_accel_help)
        actions.addWidget(btn_help)
        actions.addStretch(1)
        performance.addLayout(actions)

    def _on_recheck_clicked(self):
        """点击后给明确反馈：按钮短暂变「检测中…」+ 状态旁显示时间戳。"""
        from datetime import datetime
        from PySide6.QtCore import QTimer

        self.btn_recheck.setText("检测中…")
        self.btn_recheck.setEnabled(False)

        def done():
            self._refresh_accel()
            self.btn_recheck.setText("重新检测")
            self.btn_recheck.setEnabled(True)
            self.accel_feedback.setText(
                f"✓ 已重新检测 · {datetime.now():%H:%M:%S}"
            )
            self.accel_feedback.setVisible(True)
            QTimer.singleShot(2500, lambda: self.accel_feedback.setVisible(False))

        QTimer.singleShot(250, done)

    def _refresh_accel(self):
        status, detail = _acceleration_status()
        self.accel_status.setText(status)
        self.accel_detail.setText(detail)

    @staticmethod
    def _show_accel_help():
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(
            None,
            "加速依赖安装说明",
            "UniGal-Unpacker 的核心功能不依赖这两个库，装了只是更快。\n\n"
            "安装命令：\n"
            "  pip install numpy\n"
            "  pip install numba\n\n"
            "• 只装 numpy：部分解码路径加速\n"
            "• numpy + numba：图像解码启用 JIT 加速\n\n"
            "安装后回到本页点「重新检测」即可看到状态变化。",
        )

    # -- 存储与日志 ------------------------------------------------

    def _build_storage(self, layout, settings):
        storage = self._section("存储与日志", layout)

        self.btn_open_output = QPushButton("打开上次输出目录")
        self.btn_open_output.setObjectName("secondary")
        # 保持可点击：无记录时点击给出明确提示，而不是静默禁用
        self.btn_open_output.clicked.connect(self._open_last_output)
        storage.addWidget(self._tile(
            "输出目录", "在文件管理器中查看上一次解包的结果",
            self.btn_open_output,
        ))

        reset_all = QPushButton("恢复全部默认设置")
        reset_all.setObjectName("secondary")
        reset_all.clicked.connect(self._reset_all)
        storage.addWidget(self._tile(
            "重置", "清除所有偏好设置并恢复默认值（不影响已解包文件）",
            reset_all,
        ))

    # -- 关于 ------------------------------------------------------

    def _build_about(self, layout):
        about = self._section("关于", layout)
        from unigal import __version__
        v = QLabel(f"UniGal-Unpacker v{__version__}")
        v.setObjectName("section-title")
        about.addWidget(v)
        for text in (
            "MIT 许可证",
            "主题设计参考 Kazumi (GPL-3.0) 的设计思路，未使用其代码或素材",
            "字体: Microsoft YaHei（系统字体，未捆绑）",
        ):
            lbl = QLabel(text)
            lbl.setObjectName("hint")
            about.addWidget(lbl)

    # -- 辅助 ------------------------------------------------------

    def _section(self, title: str, parent: QVBoxLayout) -> QVBoxLayout:
        frame = QFrame()
        frame.setObjectName("card")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)
        label = QLabel(title)
        label.setObjectName("section-title")
        lay.addWidget(label)
        parent.addWidget(frame)
        return lay

    def _tile(self, title: str, desc: str, control) -> QWidget:
        """Kazumi SettingsTile 模式：左侧标题+描述，右侧控件。

        返回 QWidget 而非 QHBoxLayout：QWidget 有独立的 sizeHint，
        多个 tile 放进 QVBoxLayout 时才能正确计算各自高度，不会重叠。
        """
        tile = QWidget()
        tile.setObjectName("settings-tile")
        tile.setAttribute(Qt.WA_Hover, True)
        tile.setAttribute(Qt.WA_StyledBackground, True)
        tile.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        row = QHBoxLayout(tile)
        # 内边距让每条设置成为独立的「块」：hover 时整块填充，
        # 而不是紧贴文字的一层薄背景（QSS padding 会压扁子控件，用布局 margin）
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(16)

        text = QVBoxLayout()
        t = QLabel(title)
        d = QLabel(desc)
        d.setObjectName("hint")
        d.setWordWrap(True)
        text.addWidget(t)
        text.addWidget(d)
        text.addStretch(1)
        row.addLayout(text, 1)

        holder = QWidget()
        holder.setMinimumWidth(240)
        if isinstance(control, QHBoxLayout):
            holder.setLayout(control)
        else:
            h = QHBoxLayout(holder)
            h.setContentsMargins(0, 0, 0, 0)
            # 右对齐且不拉伸：QCheckBox 被拉伸成 240x16 后，
            # hitButton() 对中心点返回 False，鼠标点击落在热区外，
            # 看起来就像「复选框点不动」。
            h.setAlignment(Qt.AlignRight)
            h.addWidget(control, 0, Qt.AlignRight)
        row.addWidget(holder, 0, Qt.AlignRight)
        return tile

    # -- 事件 ------------------------------------------------------

    def _init_capsule(self):
        row = self.group_nav.currentRow()
        if row < 0:
            return
        rect = self.group_nav.visualItemRect(self.group_nav.item(row))
        self.group_nav.set_capsule_geometry(rect.top(), rect.height())
        self.group_nav.set_position(rect.top())
        self.group_nav.set_visible(True)

    def _on_group_changed(self, row: int):
        if 0 <= row < self.group_stack.count():
            self.group_stack.setCurrentIndex(row)
        btn = getattr(self, "btn_about", None)
        if btn is not None and btn.isChecked():
            btn.setChecked(False)

        # 胶囊滑动到新选中项
        nav = getattr(self, "group_nav", None)
        if nav is None or not hasattr(nav, "animate_to"):
            return
        if 0 <= row < nav.count() and getattr(nav, "_visible", False):
            rect = nav.visualItemRect(nav.item(row))
            nav.set_capsule_geometry(rect.top(), rect.height())
            from unigal.gui.theme import DURATION_SHORT, anim_duration
            nav.animate_to(
                rect.top(),
                anim_duration(DURATION_SHORT, self.controller._app),
            )
        else:
            nav.set_visible(False)

    def _show_about_page(self):
        """切到关于页（stack 最后一页），并清除左侧导航选中态。"""
        self.group_stack.setCurrentIndex(self.group_stack.count() - 1)
        self.group_nav.setCurrentRow(-1)
        self.group_nav.set_visible(False)
        self.btn_about.setChecked(True)

    def _refresh_swatch(self):
        """同步隐藏 combo 与徽章选中态（reset 路径调用）。"""
        if getattr(self, "_syncing_scheme", False):
            return
        self._syncing_scheme = True
        try:
            key = self.controller.theme.seed
            idx = self.cmb_seed.findData(key)
            if idx >= 0:
                self.cmb_seed.setCurrentIndex(idx)
            from unigal.gui.theme import make_scheme_badge
            for seed_key, btn in self.scheme_buttons.items():
                selected = seed_key == key
                btn.setChecked(selected)
                btn.setIcon(make_scheme_badge(seed_key, 36, selected))
        finally:
            self._syncing_scheme = False

    def _on_scheme_clicked(self, button):
        key = button.property("seed")
        if not key:
            return
        self.controller.theme.set(seed=key)
        self._refresh_swatch()
        self.controller.apply_theme()

    def _on_seed_changed(self):
        self.controller.theme.set(seed=self.cmb_seed.currentData())
        self._refresh_swatch()
        self.controller.apply_theme()

    def _on_appearance_changed(self):
        mode = ["system", "light", "dark"][self.cmb_mode.currentIndex()]
        self.controller.theme.set(
            mode=mode, oled=self.chk_oled.isChecked()
        )
        self.controller.apply_theme()

    def _on_log_lines_changed(self, value: int):
        self.controller.settings.setValue("log_max_lines", value)
        self.controller.workbench.log.setMaximumBlockCount(value)

    def _open_last_output(self):
        from PySide6.QtWidgets import QMessageBox
        path = str(self.controller.settings.value("last_output_dir", ""))
        if not path:
            QMessageBox.information(
                self, "输出目录",
                "还没有解包记录。\n\n完成一次解包后，这里就能打开上次的输出目录。",
            )
            return
        from pathlib import Path
        if not Path(path).is_dir():
            QMessageBox.warning(
                self, "输出目录",
                f"上次的输出目录不存在或已被移动：\n{path}",
            )
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _reset_all(self):
        from PySide6.QtWidgets import QMessageBox
        self.controller.settings.clear()
        self.controller.theme.set(mode="system", seed="indigo", oled=False)
        self.controller.apply_theme()
        self.cmb_mode.setCurrentIndex(0)
        self.cmb_seed.setCurrentIndex(self.cmb_seed.findData("indigo"))
        self.chk_oled.setChecked(False)
        self.chk_default_organize.setChecked(True)
        self.edit_suffix.setText("_unpacked")
        self.chk_notify.setChecked(True)
        self.chk_report.setChecked(False)
        self.chk_recursive.setChecked(True)
        self.chk_verify_magic.setChecked(True)
        self.cmb_startup.setCurrentIndex(0)
        self.chk_geometry.setChecked(True)
        self.spin_log_lines.setValue(500)
        self._refresh_swatch()
        QMessageBox.information(
            self, "已恢复默认",
            "所有偏好设置已恢复为默认值。\n\n已解包的文件不受影响。",
        )

    def _reset_appearance(self):
        self.controller.theme.set(mode="system", seed="indigo", oled=False)
        self.cmb_mode.setCurrentIndex(0)
        self.cmb_seed.setCurrentIndex(self.cmb_seed.findData("indigo"))
        self.chk_oled.setChecked(False)
        self._refresh_swatch()
        self.controller.apply_theme()
