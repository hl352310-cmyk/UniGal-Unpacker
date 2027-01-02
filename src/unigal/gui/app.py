"""PySide6 图形界面：面向解包流程的桌面应用。

功能：
- 拖拽/选择封包文件（12 引擎全部扩展名）、游戏文件夹或 zip/rar/7z 压缩包
- 文件夹/压缩包自动递归扫描其中所有封包并批量解包
- 自动识别引擎，也可手动指定（单包识别失败时的兜底）
- 可选密钥块（Kirikiri Cxdec 加密归档）
- 自定义输出目录；每包独立子目录，默认按资源类型分类（可关闭保留原始结构）
- 一键解包 + 进度显示 + 可取消
- 展示分类结果与日志

运行：python -m unigal.gui.app
依赖：pip install "unigal-unpacker[gui]"
"""

from __future__ import annotations

import sys
from pathlib import Path

# 顶层导入 PySide6（未安装时 import 报错，由 main() 捕获提示）
from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QSize,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QWidget,
)

from unigal import __version__, default_registry
from unigal.core.orchestrator import Orchestrator, UnpackerError
from unigal.gui.theme import ThemeManager


class Cancelled(Exception):
    """用户取消解包。由进度回调抛出，终止适配器循环。"""


class UnpackWorker(QThread):
    """后台解包线程，避免阻塞界面。

    两种模式：
    * 单封包：调 orchestrator.unpack()，发 finished_ok(UnpackResult)
    * 批量扫描：调 scan_unpack()，发 batch_finished(ScanUnpackReport)
    """

    progress = Signal(int, int)     # (done, total)
    finished_ok = Signal(object)    # UnpackResult（单包模式）
    batch_finished = Signal(object) # ScanUnpackReport（批量模式）
    failed = Signal(str)            # 错误信息
    cancelled = Signal()            # 用户取消

    def __init__(
        self,
        orchestrator,
        archive_path,
        output_dir,
        engine: str | None = None,
        key=None,
        *,
        batch: bool = False,
        organize_by_kind: bool = True,
        max_total_size: int = 10 * 1024**3,
        group_threshold: int = 300,
        report: bool = False,
        recursive: bool = True,
        verify_magic: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.orchestrator = orchestrator
        self.archive_path = archive_path
        self.output_dir = output_dir
        self.engine = engine
        self.key = key
        self.batch = batch
        self.organize_by_kind = organize_by_kind
        self.max_total_size = max_total_size
        self.group_threshold = group_threshold
        self.report = report
        self.recursive = recursive
        self.verify_magic = verify_magic
        self._cancel_requested = False

    def request_cancel(self) -> None:
        """请求取消。适配器在下一个文件边界生效。"""
        self._cancel_requested = True

    def _on_progress(self, done: int, total: int) -> None:
        if self._cancel_requested:
            raise Cancelled()
        self.progress.emit(done, total)

    def run(self):
        try:
            if self.batch:
                from unigal.core.batch import scan_unpack

                scan_report = scan_unpack(
                    self.archive_path,
                    self.output_dir,
                    self.orchestrator.registry,
                    organize_by_kind=self.organize_by_kind,
                    max_total_size=self.max_total_size,
                    group_threshold=self.group_threshold,
                    progress=lambda done, total, _name: self._on_progress(done, total),
                    key=self.key,
                    engine=self.engine,
                    report=self.report,
                    recursive=self.recursive,
                    verify_magic=self.verify_magic,
                )
                self.batch_finished.emit(scan_report)
            else:
                result = self.orchestrator.unpack(
                    self.archive_path,
                    self.output_dir,
                    classify=self.organize_by_kind,
                    progress=self._on_progress,
                    engine=self.engine,
                    key=self.key,
                    report=self.report,
                )
                self.finished_ok.emit(result)
        except Cancelled:
            self.cancelled.emit()
        except UnpackerError as e:
            self.failed.emit(str(e))
        except Exception as e:  # 兜底，避免线程静默崩溃
            self.failed.emit(f"未预期错误: {e}")


class SettingsDialog(QDialog):
    """设置页：解压上限等参数，用 QSettings 持久化。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        from PySide6.QtCore import QSettings
        self.settings = QSettings("UniGal-Unpacker", "Desktop")

        form = QFormLayout(self)
        self.spin_max = QDoubleSpinBox()
        self.spin_max.setRange(0.0, 1024.0)
        self.spin_max.setDecimals(1)
        self.spin_max.setSingleStep(1.0)
        self.spin_max.setSuffix(" GB")
        self.spin_max.setToolTip("压缩包解压总量上限；0 表示不限制")
        self.spin_max.setValue(float(self.settings.value("max_extract_gb", 10.0)))
        form.addRow("解压上限:", self.spin_max)

        from PySide6.QtWidgets import QSpinBox
        self.spin_group = QSpinBox()
        self.spin_group.setRange(10, 10000)
        self.spin_group.setSingleStep(50)
        self.spin_group.setToolTip("单个分类目录最多放多少个文件；超出按文件名前缀细分")
        self.spin_group.setValue(int(self.settings.value("group_threshold", 300)))
        form.addRow("每目录文件上限:", self.spin_group)

        hint = QLabel("0 = 不限制（风险自负）。ZIP/7z/RAR 压缩包解压时生效。")
        hint.setWordWrap(True)
        form.addRow(hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _save(self):
        self.settings.setValue("max_extract_gb", self.spin_max.value())
        self.settings.setValue("group_threshold", self.spin_group.value())
        self.accept()

    @staticmethod
    def _max_bytes_from_settings(settings) -> int:
        gb = float(settings.value("max_extract_gb", 10.0))
        return 0 if gb <= 0 else int(gb * 1024**3)

    @property
    def max_extract_bytes(self) -> int:
        return self._max_bytes_from_settings(self.settings)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        from PySide6.QtCore import QSettings

        self.settings = QSettings("UniGal-Unpacker", "Desktop")
        self._app = QApplication.instance()
        self.theme = ThemeManager(self.settings)

        self.setWindowTitle(f"UniGal-Unpacker v{__version__}")
        self.setMinimumSize(840, 600)
        self.setAcceptDrops(True)

        remember = str(self.settings.value("remember_geometry", "true")).lower() in (
            "true", "1", "yes"
        )
        geometry = self.settings.value("window_geometry")
        if remember and geometry:
            self.restoreGeometry(geometry)
        else:
            self.resize(1200, 800)

        self.orchestrator = Orchestrator(default_registry())
        self.worker: UnpackWorker | None = None
        self.current_archive: Path | None = None
        self.detected = None
        self.batch_mode = False
        self.rar_unavailable = False
        self.key_blocks: list[int] | None = None

        self._build_ui()
        self.theme.apply(self._app)

    # -- 界面搭建 --------------------------------------------------

    def _build_ui(self):
        from unigal.gui.pages import (
            EnginesPage,
            HistoryPage,
            SettingsPage,
            WorkbenchPage,
        )

        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        # 左侧导航 rail
        from unigal.gui.theme import make_nav_icons

        self.nav = QListWidget()
        self.nav.setObjectName("rail")
        self.nav.setFixedWidth(120)
        icons = make_nav_icons(self.theme.palette(self._app).on_surface)
        nav_tips = [
            "解包工作台：拖入封包或文件夹，一键解包",
            "引擎一览：查看 13 个已注册引擎的能力与扩展名",
            "解包历史：完成解包后在这里查看记录",
            "偏好设置：主题、解包参数、界面与存储",
        ]
        for (name, icon), tip in zip(
            zip(["工作台", "引擎", "历史", "设置"], icons), nav_tips
        ):
            item = QListWidgetItem(icon, name)
            item.setSizeHint(QSize(104, 36))
            item.setToolTip(tip)
            self.nav.addItem(item)

        # 选中态一致性：delegate 画 item 时抹掉 State_HasFocus，
        # 避免 Qt 给「刚点击的项」额外画一圈焦点框，而初始选中项没有。
        # 只去掉焦点框，不影响键盘上下键切换 currentRow。
        from unigal.gui.theme import _rgba
        from unigal.gui.widgets import NoFocusFrameDelegate
        self.nav.setMouseTracking(True)  # 让 delegate 收到 State_MouseOver
        self.nav.setItemDelegate(
            NoFocusFrameDelegate(
                self.nav, _rgba(self.theme.palette(self._app).primary, 0.10),
                radius=8,
            )
        )
        self.nav.currentRowChanged.connect(self._on_nav_changed)
        root.addWidget(self.nav)

        # 独立的滑动指示条：放到 viewport 里，pos 与 visualItemRect 同坐标系，
        # 避免 QListWidget 的 padding 让指示条偏到边缘外
        self.nav_indicator = QFrame(self.nav.viewport())
        self.nav_indicator.setObjectName("nav-indicator")
        self.nav_indicator.setFixedSize(3, 28)
        self.nav_indicator.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        # 页面容器
        self.pages = QStackedWidget()
        self.workbench = WorkbenchPage(self)
        self.engines_page = EnginesPage(self)
        self.history_page = HistoryPage(self)
        self.settings_page = SettingsPage(self)
        for page in (
            self.workbench, self.engines_page, self.history_page, self.settings_page
        ):
            self.pages.addWidget(page)
        root.addWidget(self.pages, 1)

        startup = max(0, min(self.pages.count() - 1,
                             int(self.settings.value("startup_page", 0))))
        self.nav.setCurrentRow(startup)

        # 兼容代理：让旧测试与旧代码访问的控件名继续可用
        # btn_settings 保留为一个不显示的哑按钮，_set_running 会禁用它，
        # 但真正的设置入口在左侧导航栏（解包中不应禁用导航）。
        self.btn_settings = QPushButton(self)
        self.btn_settings.setVisible(False)
        self.btn_select = self.workbench.btn_select
        self.btn_folder = self.workbench.btn_folder
        self.cmb_engine = self.workbench.cmb_engine
        self.file_label = self.workbench.file_label
        self.edit_output = self.workbench.edit_output
        self.btn_output = self.workbench.btn_output
        self.chk_organize = self.workbench.chk_organize
        self.key_label = self.workbench.key_label
        self.btn_key = self.workbench.btn_key
        self.btn_unpack = self.workbench.btn_unpack
        self.btn_cancel = self.workbench.btn_cancel
        self.progress = self.workbench.progress
        self.lbl_percent = self.workbench.lbl_percent
        self.log = self.workbench.log
        self.progress.valueChanged.connect(self._update_percent_label)
        self._apply_percent_position()

        # 键盘快捷键（P2c）
        from PySide6.QtGui import QKeySequence, QShortcut
        self.shortcut_open = QShortcut(QKeySequence.Open, self)
        self.shortcut_open.activated.connect(self._open_file_shortcut)
        self.shortcut_cancel = QShortcut(QKeySequence("Esc"), self)
        self.shortcut_cancel.activated.connect(self._cancel_unpack)
        self.shortcut_unpack = QShortcut(QKeySequence("Ctrl+Return"), self)
        self.shortcut_unpack.activated.connect(self._start_unpack)

    def _open_file_shortcut(self):
        """Ctrl+O：切回工作台并打开文件选择框。"""
        self.nav.setCurrentRow(0)
        self._select_file()

    def apply_theme(self) -> None:
        """统一入口：应用主题并刷新随主题变化的页面。"""
        self.theme.apply(self._app)
        if hasattr(self, "engines_page"):
            self.engines_page.refresh_theme()

    def _fade_in_page(self, page: QWidget) -> None:
        """页面切换淡入；系统要求减少动画时直接跳过。"""
        from unigal.gui.theme import DURATION_MEDIUM, anim_duration

        duration = anim_duration(DURATION_MEDIUM, self._app)
        if duration <= 0:
            return
        effect = QGraphicsOpacityEffect(page)
        effect.setOpacity(0.0)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", page)
        anim.setDuration(duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        # 动画结束后移除 effect，避免长期占用 GPU 合成层
        anim.finished.connect(lambda: page.setGraphicsEffect(None))
        anim.start()

    def _move_nav_indicator(self, row: int) -> None:
        """把指示条移到指定导航项左侧，带 160ms 滑动。"""
        item = self.nav.item(row)
        if item is None:
            return
        rect = self.nav.visualItemRect(item)
        from unigal.gui.theme import DURATION_SHORT, anim_duration

        duration = anim_duration(DURATION_SHORT, self._app)
        target = rect.top() + (rect.height() - 28) // 2
        if duration <= 0:
            self.nav_indicator.move(0, target)
            return
        anim = getattr(self, "_indicator_anim", None)
        if anim is None:
            anim = QPropertyAnimation(self.nav_indicator, b"pos", self)
            anim.setDuration(duration)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            self._indicator_anim = anim
        anim.stop()
        anim.setStartValue(self.nav_indicator.pos())
        anim.setEndValue(QPoint(0, target))
        anim.start()

    def _on_nav_changed(self, row: int):
        if 0 <= row < self.pages.count():
            self.pages.setCurrentIndex(row)
            if getattr(self, "_nav_ready", False):
                self._fade_in_page(self.pages.widget(row))
                self._move_nav_indicator(row)
            else:
                self._nav_ready = True
                # 首次布局尚未完成，延后到事件循环空档定位
                QTimer.singleShot(0, lambda: self._move_nav_indicator(row))
            if row == 0:
                self.workbench.setFocus()
            elif row == 2:
                # 切到历史页时刷新，确保看到最新记录
                refresh = getattr(self.history_page, "refresh", None)
                if refresh is not None:
                    refresh()

    # -- 交互 ------------------------------------------------------

    @staticmethod
    def _archive_filter() -> str:
        """从注册表生成过滤器，首项即含压缩包，避免默认筛选漏掉。"""
        exts = sorted({
            ext.lower()
            for adapter in default_registry().all()
            for ext in adapter.extensions
        })
        return (
            "封包与压缩包 ("
            + " ".join(f"*{e}" for e in exts + [".zip", ".rar", ".7z"])
            + ");;游戏压缩包 (*.zip *.rar *.7z);;所有文件 (*)"
        )

    def _open_settings(self):
        """兼容入口：跳转到设置页（原为弹出 SettingsDialog）。"""
        row = self.nav.findItems("设置", Qt.MatchExactly)
        if row:
            self.nav.setCurrentItem(row[0])

    def _select_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择封包文件或游戏压缩包", "", self._archive_filter()
        )
        if path:
            self._set_archive(Path(path))

    def _select_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, "选择游戏文件夹（自动扫描其中所有封包）"
        )
        if path:
            self._set_archive(Path(path))

    def _choose_output(self):
        start = str(self.current_archive.parent) if self.current_archive else ""
        path = QFileDialog.getExistingDirectory(self, "选择输出目录", start)
        if path:
            self.edit_output.setText(path)

    def _choose_key(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择密钥块文件", "",
            "密钥材料 (*.bin *.dat *.tjs *.json);;所有文件 (*)"
        )
        if not path:
            return
        try:
            from unigal.core.keys import prepare_key_file
            self.key_blocks = prepare_key_file(path)
        except (OSError, ValueError) as e:
            self.key_blocks = None
            self._log(f"[错误] 密钥块加载失败: {e}")
            QMessageBox.critical(self, "密钥块", str(e))
            return
        # .tjs 返回路径字符串（SenrenCxCrypt 需要整份脚本），
        # .json 同样返回路径字符串（HXV4 drip_program，适配器解析为
        # DripProgram）；其它返回整数列表，显示要区分
        if isinstance(self.key_blocks, str):
            detail = ("HXV4 drip_program" if path.lower().endswith(".json")
                      else "TJS 脚本")
        else:
            detail = f"{len(self.key_blocks)} 个 u32"
        self.key_label.setText(f"{Path(path).name}（{detail}）")
        self.key_label.setStyleSheet("")
        self._log(f"已加载密钥块: {Path(path).name}")

    def _on_engine_changed(self):
        # 手动指定引擎时，即使 magic 不符也允许解包
        self._refresh_unpack_enabled()

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.workbench.drop_card.set_active(True)

    def dragLeaveEvent(self, event):
        """拖出窗口时恢复拖放区常态。"""
        self.workbench.drop_card.set_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent):
        self.workbench.drop_card.set_active(False)
        urls = event.mimeData().urls()
        if urls:
            self._set_archive(Path(urls[0].toLocalFile()))
        event.acceptProposedAction()

    def _set_archive(self, path: Path):
        from unigal.core.container import (
            CONTAINER_EXTS,
            detect_container_format,
            rar_backend_available,
        )

        self.current_archive = path
        self._record_recent(str(path))
        fmt = detect_container_format(path)
        self.batch_mode = path.is_dir() or fmt is not None
        self.file_label.setText(str(path) + ("  [批量扫描]" if self.batch_mode else ""))
        suffix = str(self.settings.value("output_suffix", "_unpacked"))
        self.edit_output.setText(str(path.with_name(f"{path.stem}{suffix}")))

        self.rar_unavailable = False
        if self.batch_mode:
            self.detected = None
            kind = "游戏文件夹" if path.is_dir() else f"{fmt.upper()} 压缩包"
            self._log(f"{kind}: {path.name} — 开始后自动扫描其中所有封包")
            if fmt == "rar" and not rar_backend_available():
                self._log(
                    "[错误] 当前系统缺少 RAR 解压后端（unrar / unar / bsdtar）。"
                    "请安装后重试，或先用其他工具把 RAR 解压成文件夹。"
                )
                self.rar_unavailable = True
        elif path.is_file() and path.suffix.lower() in CONTAINER_EXTS:
            self._log(
                f"[错误] {path.name} 的扩展名像压缩包，但内容格式不符或已损坏。"
            )
        else:
            self.detected = self.orchestrator.registry.detect(path)
            if self.detected:
                self._log(f"已识别引擎: {self.detected.display_name}")
            else:
                self._log(f"[警告] 未识别的引擎: {path.name}（可在上方手动指定）")

        self._refresh_unpack_enabled()

    def _refresh_unpack_enabled(self) -> None:
        """按「已选目标 + 可解包条件」决定能否开始。"""
        if self.current_archive is None:
            self.btn_unpack.setEnabled(False)
            return
        if getattr(self, "batch_mode", False):
            # 目录/压缩包交给扫描器识别，不需要这里 detect
            self.btn_unpack.setEnabled(not getattr(self, "rar_unavailable", False))
            return
        ready = bool(self.cmb_engine.currentData()) or self.detected is not None
        self.btn_unpack.setEnabled(ready)

    # -- 解包 ------------------------------------------------------

    def _start_unpack(self):
        if not self.current_archive:
            return

        output = self.edit_output.text().strip()
        output_dir = Path(output) if output else self.current_archive.with_name(
            f"{self.current_archive.stem}_unpacked"
        )

        self.settings.setValue("last_output_dir", str(output_dir))

        self._set_running(True)
        self.progress.setValue(0)
        self._log(f"开始解包: {self.current_archive.name}")
        self._log(f"输出目录: {output_dir}")
        if self.chk_organize.isChecked():
            self._log("模式: 按资源类型分类到子目录")
        else:
            self._log("模式: 保留包内原始结构")

        self.worker = UnpackWorker(
            self.orchestrator,
            self.current_archive,
            output_dir,
            engine=self.cmb_engine.currentData(),
            key=self.key_blocks,
            batch=getattr(self, "batch_mode", False),
            organize_by_kind=self.chk_organize.isChecked(),
            max_total_size=SettingsDialog._max_bytes_from_settings(self.settings),
            group_threshold=int(self.settings.value("group_threshold", 300)),
            report=str(self.settings.value("write_report", "false")).lower() in (
                "true", "1", "yes"
            ),
            recursive=str(self.settings.value("batch_recursive", "true")).lower() in (
                "true", "1", "yes"
            ),
            verify_magic=str(self.settings.value("verify_magic", "true")).lower() in (
                "true", "1", "yes"
            ),
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_finished)
        self.worker.batch_finished.connect(self._on_batch_finished)
        self.worker.failed.connect(self._on_failed)
        self.worker.cancelled.connect(self._on_cancelled)
        self.worker.start()

    def _cancel_unpack(self):
        if self.worker is not None:
            self.worker.request_cancel()
            self.btn_cancel.setEnabled(False)
            self._log("已请求取消，等待当前文件处理完成…")

    def _apply_percent_position(self):
        """按设置决定百分比显示：进度条旁 / 不显示。"""
        mode = str(self.settings.value("progress_percent_position", "side"))
        self.progress.setTextVisible(False)   # 条内文字在细进度条上不可读
        self.lbl_percent.setVisible(mode != "none")
        self._update_percent_label(self.progress.value())

    def _update_percent_label(self, value: int):
        self.lbl_percent.setText(f"{value}%")

    def _on_progress(self, done: int, total: int):
        if total <= 0:
            return
        target = int(done / total * 100)
        from unigal.gui.theme import DURATION_MICRO, anim_duration

        # 大批量解包时关闭补间：频繁重绘会拖慢主线程
        if total > 1000 or anim_duration(DURATION_MICRO, self._app) <= 0:
            self.progress.setValue(target)
            return

        anim = getattr(self, "_progress_anim", None)
        if anim is None:
            anim = QPropertyAnimation(self.progress, b"value", self.progress)
            anim.setDuration(DURATION_MICRO)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            self._progress_anim = anim
        anim.stop()
        anim.setStartValue(self.progress.value())
        anim.setEndValue(target)
        anim.start()

    def _flash_complete(self):
        """完成微动效：进度条短暂闪 success 色，300ms 后恢复。"""
        from PySide6.QtCore import QTimer

        from unigal.gui.theme import DURATION_MEDIUM, anim_duration

        if anim_duration(DURATION_MEDIUM, self._app) <= 0:
            return
        success = self.theme.palette(self._app).success
        self.progress.setStyleSheet(
            f"QProgressBar::chunk {{ background: {success}; border-radius: 8px; }}"
        )
        QTimer.singleShot(300, self._apply_percent_position)

    def _on_finished(self, result):
        self.progress.setValue(100)
        self._flash_complete()
        self._record_history(
            getattr(self, "current_archive", "") or result.archive_path,
            engine=result.engine_name,
            files=result.total,
            output=result.output_dir,
        )
        self._log(f"解包完成: {result.engine_name}")
        self._log(f"输出目录: {result.output_dir}")
        self._log(f"共解出 {result.total} 个文件")
        for kind, cnt in sorted(result.count_by_kind().items(), key=lambda kv: -kv[1]):
            self._log(f"  - {kind.value}: {cnt}")
        for w in result.warnings:
            self._log(f"[警告] {w}")
        self._set_running(False)
        if str(self.settings.value("notify_on_complete", "true")).lower() in (
            "true", "1", "yes"
        ):
            QMessageBox.information(self, "完成", f"解包完成，共 {result.total} 个文件")

    def _on_batch_finished(self, report):
        self.progress.setValue(100)
        self._flash_complete()
        self._record_history(
            getattr(self, "current_archive", "") or report.source,
            engine=f"批量扫描 ({report.archives_found} 封包)",
            files=report.total_files,
            output=report.output_dir,
            batch=True,
        )
        self._log(f"批量扫描完成: 发现 {report.archives_found} 个封包")
        self._log(f"成功解包: {len(report.results)} 个")
        self._log(
            f"共解出 {report.total_files} 个文件，失败 {report.total_failed}"
            f"，跳过 {sum(r.skipped for r in report.results)}"
        )
        self._log(f"输出目录: {report.output_dir}")
        for kind, cnt in sorted(report.count_by_kind().items(), key=lambda kv: -kv[1]):
            self._log(f"  - {kind}: {cnt}")
        # 每个封包的 result.warnings 在批量模式也要浮出水面（1.7.0 的真实
        # 反馈：HXV4 无密钥整包写密文垃圾，日志里却毫无提示）。相同警告
        # 去重计数，避免 16 个封包刷 16 行同样的提示。
        warned: dict[str, int] = {}
        for r in report.results:
            for w in r.warnings:
                warned[w] = warned.get(w, 0) + 1
        for w, n in warned.items():
            prefix = f"[警告·{n} 个封包] " if n > 1 else "[警告] "
            self._log(prefix + w)
        for err in report.errors:
            self._log(f"[提示] {err}")
        self._set_running(False)
        if str(self.settings.value("notify_on_complete", "true")).lower() in (
            "true", "1", "yes"
        ):
            QMessageBox.information(
                self, "批量解包完成",
                f"发现 {report.archives_found} 个封包，解出 {report.total_files} 个文件",
            )

    def _on_failed(self, msg: str):
        self._log(f"[错误] {msg}")
        self._set_running(False)
        QMessageBox.critical(self, "错误", msg)

    def _on_cancelled(self):
        self._log("已取消")
        self._set_running(False)

    def _set_running(self, running: bool):
        self.btn_select.setEnabled(not running)
        self.btn_folder.setEnabled(not running)
        self.btn_output.setEnabled(not running)
        self.btn_key.setEnabled(not running)
        self.btn_settings.setEnabled(not running)
        self.cmb_engine.setEnabled(not running)
        self.btn_cancel.setEnabled(running)
        if running:
            self.btn_unpack.setEnabled(False)
            self._busy_dots = 0
            self._busy_timer = getattr(self, "_busy_timer", None)
            if self._busy_timer is None:
                self._busy_timer = QTimer(self)
                self._busy_timer.setInterval(120)
                self._busy_timer.timeout.connect(self._tick_busy)
            self._busy_timer.start()
            self._tick_busy()
        else:
            timer = getattr(self, "_busy_timer", None)
            if timer is not None:
                timer.stop()
            self.btn_unpack.setText("开始解包")
            self._refresh_unpack_enabled()

    def _tick_busy(self):
        """运行中按钮的循环点指示：解包中 · / ·· / ···。"""
        self._busy_dots = (getattr(self, "_busy_dots", 0) + 1) % 4
        self.btn_unpack.setText("解包中" + "·" * self._busy_dots)

    # -- 解包历史 --------------------------------------------------

    def _load_history(self) -> list[dict]:
        """读取解包历史（QSettings 存 JSON 字符串，零外部依赖）。"""
        import json
        raw = self.settings.value("unpack_history", "[]")
        try:
            data = json.loads(str(raw))
            return data if isinstance(data, list) else []
        except (ValueError, TypeError):
            return []

    def _record_history(self, source, *, engine: str, files: int,
                        output, batch: bool = False) -> None:
        """记录一次解包完成（最多 50 条，新的在前）。"""
        import json
        from datetime import datetime

        items = self._load_history()
        entry = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "source": str(source),
            "engine": str(engine),
            "files": int(files),
            "output": str(output),
            "batch": bool(batch),
        }
        # 同源同输出视为同一条，更新时间和数量
        items = [
            it for it in items
            if not (it.get("source") == entry["source"]
                    and it.get("output") == entry["output"])
        ]
        items.insert(0, entry)
        self.settings.setValue("unpack_history", json.dumps(
            items[:50], ensure_ascii=False
        ))
        refresh = getattr(self.history_page, "refresh", None)
        if refresh is not None:
            refresh()

    def _recent_files(self) -> list[str]:
        raw = self.settings.value("recent_files", "")
        return [p for p in str(raw).split("|") if p]

    def _record_recent(self, path: str) -> None:
        items = self._recent_files()
        if path in items:
            items.remove(path)
        items.insert(0, path)
        self.settings.setValue("recent_files", "|".join(items[:5]))
        # 同步工作台下拉（若已构建）
        combo = getattr(getattr(self, "workbench", None), "cmb_recent", None)
        if combo is not None:
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("最近文件…", None)
            for item in items[:5]:
                combo.addItem(Path(item).name, item)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)

    def _open_recent(self, index: int) -> None:
        if index <= 0:
            return
        path = self.workbench.cmb_recent.itemData(index)
        if path and Path(path).exists():
            self._set_archive(Path(path))

    def _log(self, text: str):
        """按前缀给日志着色，便于扫读（错误红 / 警告橙 / 完成绿）。"""
        from datetime import datetime

        from PySide6.QtGui import QTextCharFormat

        # 先按原始前缀判色，再加时间戳（避免时间戳破坏前缀匹配）
        color = None
        if text.startswith("[错误]"):
            color = "danger"
        elif text.startswith("[警告]"):
            color = "warning"
        elif text.startswith(("解包完成", "批量扫描完成")):
            color = "success"

        if str(self.settings.value("log_timestamp", "false")).lower() in (
            "true", "1", "yes"
        ):
            text = f"[{datetime.now():%H:%M:%S}] {text}"

        fmt = QTextCharFormat()
        if color is not None:
            fmt.setForeground(self.theme.palette(self._app).qcolor(color))
        else:
            fmt.setForeground(self.theme.palette(self._app).qcolor("on_surface"))

        cursor = self.log.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(text + "\n", fmt)
        cursor.movePosition(cursor.MoveOperation.End)
        self.log.setTextCursor(cursor)
        if str(self.settings.value("log_auto_scroll", "true")).lower() in (
            "true", "1", "yes"
        ):
            self.log.ensureCursorVisible()

    def closeEvent(self, event):
        """退出时保存窗口几何，供「记住窗口大小与位置」使用。"""
        remember = str(self.settings.value("remember_geometry", "true")).lower() in (
            "true", "1", "yes"
        )
        if remember:
            self.settings.setValue("window_geometry", self.saveGeometry())
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    app.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    # QSS 不做字体回退，应用级字体兜底保证中文无衬线
    app.setFont(QFont("Microsoft YaHei", 9))
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
