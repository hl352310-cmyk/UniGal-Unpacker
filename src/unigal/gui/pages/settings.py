"""设置页：外观 + 解包参数。

沿用 Kazumi 的 SettingsTile 模式：内容区最大宽度 960 居中，
每行 = 左侧标题/描述 + 右侧控件，不用 QFormLayout（避免左对齐留白）。
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from unigal.gui.theme import SEED_LABELS, SEEDS
from unigal.gui.widgets import ContentArea


class SettingsPage(QWidget):
    """设置页面，直接读写 MainWindow.settings 与 ThemeManager。"""

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setObjectName("settings")
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        content = ContentArea()
        root.addWidget(content)

        layout = content.body
        layout.setSpacing(16)

        title = QLabel("设置")
        title.setObjectName("title")
        layout.addWidget(title)

        # -- 外观 --------------------------------------------------
        appearance = self._section("外观", layout)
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

        # 恢复默认：描边次按钮，放卡片右下角
        reset_row = QHBoxLayout()
        reset_row.addStretch(1)
        reset = QPushButton("恢复默认外观")
        reset.setObjectName("secondary")
        reset.clicked.connect(self._reset_appearance)
        reset_row.addWidget(reset)
        appearance.addLayout(reset_row)

        # -- 解包 --------------------------------------------------
        unpack = self._section("解包", layout)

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

        layout.addStretch(1)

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
