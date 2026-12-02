"""设置页：外观 + 解包参数。

沿用 Kazumi 的分区模式：内容区最大宽度 1000 居中，
分组标题 + 若干行 tile（普通 / 开关 / 下拉 / 数值）。
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from unigal.gui.theme import SEEDS


class SettingsPage(QWidget):
    """设置页面，直接读写 MainWindow.settings 与 ThemeManager。"""

    def __init__(self, window):
        super().__init__()
        self.controller = window
        self.setObjectName("settings")
        self._build()

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        inner = QVBoxLayout(container)
        inner.setContentsMargins(32, 24, 32, 24)
        inner.setSpacing(16)
        self._outer_layout = inner

        title = QLabel("设置")
        title.setObjectName("title")
        inner.addWidget(title)

        # -- 外观 --------------------------------------------------
        appearance = self._section("外观")
        form = QFormLayout()
        form.setSpacing(12)

        self.cmb_mode = QComboBox()
        self.cmb_mode.addItems(["跟随系统", "浅色", "深色"])
        mode_idx = {"system": 0, "light": 1, "dark": 2}.get(
            self.controller.theme.mode, 0
        )
        self.cmb_mode.setCurrentIndex(mode_idx)
        self.cmb_mode.currentIndexChanged.connect(self._on_appearance_changed)
        form.addRow("主题模式", self.cmb_mode)

        self.cmb_seed = QComboBox()
        for key, value in SEEDS.items():
            self.cmb_seed.addItem(f"{key} ({value})", key)
        idx = self.cmb_seed.findData(self.controller.theme.seed)
        if idx >= 0:
            self.cmb_seed.setCurrentIndex(idx)
        self.cmb_seed.currentIndexChanged.connect(self._on_appearance_changed)
        form.addRow("主题色", self.cmb_seed)

        self.chk_oled = QCheckBox("OLED 纯黑（仅深色模式）")
        self.chk_oled.setChecked(self.controller.theme.oled)
        self.chk_oled.stateChanged.connect(self._on_appearance_changed)
        form.addRow("", self.chk_oled)

        appearance.addLayout(form)

        # -- 解包 --------------------------------------------------
        unpack = self._section("解包")
        uform = QFormLayout()
        uform.setSpacing(12)

        settings = self.controller.settings
        self.spin_max = QDoubleSpinBox()
        self.spin_max.setRange(0.0, 1024.0)
        self.spin_max.setDecimals(1)
        self.spin_max.setSingleStep(1.0)
        self.spin_max.setSuffix(" GB")
        self.spin_max.setValue(float(settings.value("max_extract_gb", 10.0)))
        self.spin_max.valueChanged.connect(
            lambda v: settings.setValue("max_extract_gb", v)
        )
        uform.addRow("解压上限", self.spin_max)

        self.spin_group = QSpinBox()
        self.spin_group.setRange(10, 10000)
        self.spin_group.setSingleStep(50)
        self.spin_group.setValue(int(settings.value("group_threshold", 300)))
        self.spin_group.valueChanged.connect(
            lambda v: settings.setValue("group_threshold", v)
        )
        uform.addRow("每目录文件上限", self.spin_group)

        hint = QLabel("0 = 不限制（风险自负）；压缩包解压与输出分组即时生效")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        uform.addRow("", hint)

        unpack.addLayout(uform)

        # -- 关于 --------------------------------------------------
        about = self._section("关于")
        from unigal import __version__
        about.addWidget(QLabel(f"UniGal-Unpacker v{__version__}"))
        about.addWidget(QLabel("MIT 许可证 · 主题设计参考 Kazumi (GPL-3.0) 的设计思路"))
        about.addWidget(QLabel("字体回退: MiSans → Microsoft YaHei → sans-serif"))

        inner.addStretch(1)
        container.setMaximumWidth(1000)
        scroll.setWidget(container)
        outer.addWidget(scroll)

    def _section(self, title: str) -> QVBoxLayout:
        """返回一个已置于卡片 QFrame 内的布局，调用方可继续 addLayout/addWidget。"""
        frame = QFrame()
        frame.setObjectName("card")
        lay = QVBoxLayout(frame)
        label = QLabel(title)
        label.setObjectName("subtitle")
        lay.addWidget(label)
        # 调用方拿到布局继续填内容；frame 由这里挂到主布局
        self._outer_layout.addWidget(frame)
        return lay

    def _on_appearance_changed(self):
        mode = ["system", "light", "dark"][self.cmb_mode.currentIndex()]
        seed = self.cmb_seed.currentData() or "indigo"
        self.controller.theme.set(
            mode=mode, seed=seed, oled=self.chk_oled.isChecked()
        )
        self.controller.theme.apply(self.controller._app)
