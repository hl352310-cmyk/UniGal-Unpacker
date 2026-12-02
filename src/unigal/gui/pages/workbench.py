"""工作台页：拖放区 + 文件选择 + 解包配置 + 进度与日志。

保持控件对象名与属性名不变，MainWindow 通过兼容代理暴露它们。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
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
    QVBoxLayout,
    QWidget,
)

from unigal import __version__


class WorkbenchPage(QWidget):
    """解包主界面。所有控件都挂在本页上，由 MainWindow 驱动。"""

    def __init__(self, window):
        super().__init__()
        self.controller = window  # 控制器（MainWindow）
        self.setObjectName("workbench")
        self._build()

    def _build(self):
        from PySide6.QtWidgets import QSizePolicy

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # 拖放区卡片
        drop = QFrame()
        drop.setObjectName("card")
        drop.setMinimumHeight(150)
        drop_lay = QVBoxLayout(drop)
        drop_lay.setAlignment(Qt.AlignCenter)

        title = QLabel("拖入封包文件、游戏文件夹或压缩包")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignCenter)
        drop_lay.addWidget(title)

        hint = QLabel(
            "支持 13 个引擎 · 单个封包 / 整游戏批量解包 · ZIP / RAR / 7z"
        )
        hint.setObjectName("hint")
        hint.setAlignment(Qt.AlignCenter)
        drop_lay.addWidget(hint)

        row1 = QHBoxLayout()
        self.btn_select = QPushButton("选择封包 / 压缩包")
        self.btn_select.clicked.connect(self.controller._select_file)
        row1.addWidget(self.btn_select, 2)

        self.btn_folder = QPushButton("选择游戏文件夹")
        self.btn_folder.clicked.connect(self.controller._select_folder)
        row1.addWidget(self.btn_folder, 2)
        drop_lay.addLayout(row1)
        layout.addWidget(drop)

        # 当前目标
        self.file_label = QLabel("未选择文件")
        self.file_label.setObjectName("subtitle")
        self.file_label.setAlignment(Qt.AlignCenter)
        self.file_label.setWordWrap(True)
        layout.addWidget(self.file_label)

        # 配置区
        config = QFrame()
        config.setObjectName("card")
        cfg_lay = QVBoxLayout(config)

        row_engine = QHBoxLayout()
        row_engine.addWidget(QLabel("引擎:"))
        self.cmb_engine = QComboBox()
        self.cmb_engine.addItem("自动识别", None)
        for a in self.controller.orchestrator.registry.all():
            self.cmb_engine.addItem(f"{a.display_name} ({a.engine_id})", a.engine_id)
        self.cmb_engine.currentIndexChanged.connect(self.controller._on_engine_changed)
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

        layout.addWidget(config)

        # 操作按钮
        row4 = QHBoxLayout()
        self.btn_unpack = QPushButton("开始解包")
        self.btn_unpack.setEnabled(False)
        self.btn_unpack.clicked.connect(self.controller._start_unpack)
        row4.addWidget(self.btn_unpack, 2)

        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.controller._cancel_unpack)
        self.btn_cancel.setObjectName("secondary")
        row4.addWidget(self.btn_cancel, 1)
        layout.addLayout(row4)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("解包日志…")
        layout.addWidget(self.log)

        # 让日志区吃掉剩余空间
        self.log.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def append_log(self, text: str) -> None:
        self.log.appendPlainText(text)
