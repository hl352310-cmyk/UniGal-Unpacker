"""设置页：外观 + 解包参数。

沿用 Kazumi 的 SettingsTile 模式：内容区最大宽度 1000 居中，
每行 = 左侧标题/描述 + 右侧控件，不用 QFormLayout（避免左对齐留白）。
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from unigal.gui.theme import SEED_LABELS, SEEDS


class SettingsPage(QWidget):
    """设置页面，直接读写 MainWindow.settings 与 ThemeManager。"""

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setObjectName("settings")
        self._build()

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        inner = QVBoxLayout(container)
        inner.setContentsMargins(32, 20, 32, 20)
        inner.setSpacing(16)
        container.setMaximumWidth(1000)
        scroll.setWidget(container)
        outer.addWidget(scroll)

        title = QLabel("设置")
        title.setObjectName("subtitle")
        inner.addWidget(title)

        # -- 外观 --------------------------------------------------
        appearance = self._section("外观", inner)
        self.cmb_mode = QComboBox()
        self.cmb_mode.addItems(["跟随系统", "浅色", "深色"])
        self.cmb_mode.setCurrentIndex(
            {"system": 0, "light": 1, "dark": 2}.get(
                self.controller.theme.mode, 0
            )
        )
        self.cmb_mode.currentIndexChanged.connect(self._on_appearance_changed)
        appearance.addLayout(self._tile(
            "主题模式", "跟随系统 / 浅色 / 深色", self.cmb_mode
        ))

        self.cmb_seed = QComboBox()
        for key in SEEDS:
            self.cmb_seed.addItem(SEED_LABELS.get(key, key), key)
        idx = self.cmb_seed.findData(self.controller.theme.seed)
        if idx >= 0:
            self.cmb_seed.setCurrentIndex(idx)
        self.cmb_seed.currentIndexChanged.connect(self._on_seed_changed)
        self.seed_swatch = QLabel()
        self.seed_swatch.setFixedSize(20, 20)
        seed_row = QHBoxLayout()
        seed_row.addWidget(self.cmb_seed, 1)
        seed_row.addWidget(self.seed_swatch)
        appearance.addLayout(self._tile(
            "主题色", "决定按钮、进度条与选中态颜色", seed_row
        ))
        self._refresh_swatch()

        self.chk_oled = QCheckBox()
        self.chk_oled.setChecked(self.controller.theme.oled)
        self.chk_oled.stateChanged.connect(self._on_appearance_changed)
        appearance.addLayout(self._tile(
            "OLED 纯黑",
            "深色模式下使用纯黑背景，可省电并减少发光",
            self.chk_oled,
        ))

        reset = QPushButton("恢复默认外观")
        reset.setObjectName("secondary")
        reset.clicked.connect(self._reset_appearance)
        appearance.addLayout(self._tile(
            "重置", "回到靛蓝 + 跟随系统 + OLED 关闭", reset
        ))

        # -- 解包 --------------------------------------------------
        unpack = self._section("解包", inner)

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
        unpack.addLayout(self._tile(
            "解压上限", "0 = 不限制（风险自负）；压缩包解压时生效", self.spin_max
        ))

        self.spin_group = QSpinBox()
        self.spin_group.setRange(10, 10000)
        self.spin_group.setSingleStep(50)
        self.spin_group.setValue(int(settings.value("group_threshold", 300)))
        self.spin_group.valueChanged.connect(
            lambda v: settings.setValue("group_threshold", v)
        )
        unpack.addLayout(self._tile(
            "每目录文件上限", "输出分组超过此值则按文件名前缀细分", self.spin_group
        ))

        # -- 关于 --------------------------------------------------
        about = self._section("关于", inner)
        from unigal import __version__
        v = QLabel(f"UniGal-Unpacker v{__version__}")
        v.setObjectName("subtitle")
        about.addWidget(v)
        for text in (
            "MIT 许可证",
            "主题设计参考 Kazumi (GPL-3.0) 的设计思路，未使用其代码或素材",
            "字体: Microsoft YaHei（系统字体，未捆绑）",
        ):
            lbl = QLabel(text)
            lbl.setObjectName("hint")
            about.addWidget(lbl)

        inner.addStretch(1)

    def _section(self, title: str, parent: QVBoxLayout) -> QVBoxLayout:
        frame = QFrame()
        frame.setObjectName("card")
        lay = QVBoxLayout(frame)
        lay.setSpacing(8)
        label = QLabel(title)
        label.setObjectName("subtitle")
        lay.addWidget(label)
        parent.addWidget(frame)
        return lay

    def _tile(self, title: str, desc: str, control) -> QHBoxLayout:
        """Kazumi SettingsTile 模式：左侧标题+描述，右侧控件。"""
        row = QHBoxLayout()
        text = QVBoxLayout()
        t = QLabel(title)
        d = QLabel(desc)
        d.setObjectName("hint")
        d.setWordWrap(True)
        text.addWidget(t)
        text.addWidget(d)
        row.addLayout(text, 1)
        if isinstance(control, QHBoxLayout):
            row.addLayout(control)
        else:
            row.addWidget(control)
        return row

    def _refresh_swatch(self):
        key = self.controller.theme.seed
        from unigal.gui.theme import derive_palette
        color = derive_palette(key, dark=False).primary
        self.seed_swatch.setStyleSheet(
            f"background: {color}; border-radius: 4px; border: 1px solid #888;"
        )

    def _on_seed_changed(self):
        self.controller.theme.set(seed=self.cmb_seed.currentData())
        self._refresh_swatch()
        self.controller.theme.apply(self.controller._app)

    def _on_appearance_changed(self):
        mode = ["system", "light", "dark"][self.cmb_mode.currentIndex()]
        self.controller.theme.set(
            mode=mode, oled=self.chk_oled.isChecked()
        )
        self.controller.theme.apply(self.controller._app)

    def _reset_appearance(self):
        self.controller.theme.set(mode="system", seed="indigo", oled=False)
        self.cmb_mode.setCurrentIndex(0)
        self.cmb_seed.setCurrentIndex(self.cmb_seed.findData("indigo"))
        self.chk_oled.setChecked(False)
        self._refresh_swatch()
        self.controller.theme.apply(self.controller._app)
