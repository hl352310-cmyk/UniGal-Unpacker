"""PySide6 图形界面：面向解包流程的桌面应用。

功能：
- 拖拽/选择归档文件（12 引擎的全部扩展名，由注册表动态生成）
- 自动识别引擎，也可手动指定（识别失败时的兜底）
- 可选密钥块（Kirikiri Cxdec 加密归档）
- 自定义输出目录
- 一键解包 + 进度显示 + 可取消
- 展示分类结果与日志

运行：python -m unigal.gui.app
依赖：pip install "unigal-unpacker[gui]"
"""

from __future__ import annotations

import sys
from pathlib import Path

from unigal import __version__, default_registry
from unigal.core.keys import load_key_file
from unigal.core.orchestrator import Orchestrator, UnpackerError

# 顶层导入 PySide6（未安装时 import 报错，由 main() 捕获提示）
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class Cancelled(Exception):
    """用户取消解包。由进度回调抛出，终止适配器循环。"""


class UnpackWorker(QThread):
    """后台解包线程，避免阻塞界面。"""

    progress = Signal(int, int)     # (done, total)
    finished_ok = Signal(object)    # UnpackResult
    failed = Signal(str)            # 错误信息
    cancelled = Signal()            # 用户取消

    def __init__(
        self,
        orchestrator,
        archive_path,
        output_dir,
        engine: str | None = None,
        key=None,
        parent=None,
    ):
        super().__init__(parent)
        self.orchestrator = orchestrator
        self.archive_path = archive_path
        self.output_dir = output_dir
        self.engine = engine
        self.key = key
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
            result = self.orchestrator.unpack(
                self.archive_path,
                self.output_dir,
                classify=True,
                progress=self._on_progress,
                engine=self.engine,
                key=self.key,
            )
            self.finished_ok.emit(result)
        except Cancelled:
            self.cancelled.emit()
        except UnpackerError as e:
            self.failed.emit(str(e))
        except Exception as e:  # 兜底，避免线程静默崩溃
            self.failed.emit(f"未预期错误: {e}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"UniGal-Unpacker v{__version__}")
        self.resize(720, 600)
        self.setAcceptDrops(True)

        self.orchestrator = Orchestrator(default_registry())
        self.worker: UnpackWorker | None = None
        self.current_archive: Path | None = None
        self.detected = None
        self.key_blocks: list[int] | None = None

        self._build_ui()

    # -- 界面搭建 --------------------------------------------------

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        title = QLabel("拖入封包文件，或点击按钮选择")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 16px; padding: 10px;")
        layout.addWidget(title)

        engines = self.orchestrator.registry.all()
        engine_text = "已注册引擎: " + "、".join(
            f"{a.display_name}({a.engine_id})" for a in engines
        )
        engine_label = QLabel(engine_text)
        engine_label.setAlignment(Qt.AlignCenter)
        engine_label.setStyleSheet("color: gray;")
        layout.addWidget(engine_label)

        # 文件选择 + 引擎选择
        row1 = QHBoxLayout()
        self.btn_select = QPushButton("选择封包文件")
        self.btn_select.clicked.connect(self._select_file)
        row1.addWidget(self.btn_select, 2)

        row1.addWidget(QLabel("引擎:"))
        self.cmb_engine = QComboBox()
        self.cmb_engine.addItem("自动识别", None)
        for a in engines:
            self.cmb_engine.addItem(f"{a.display_name} ({a.engine_id})", a.engine_id)
        self.cmb_engine.currentIndexChanged.connect(self._on_engine_changed)
        row1.addWidget(self.cmb_engine, 1)
        layout.addLayout(row1)

        # 当前文件
        self.file_label = QLabel("未选择文件")
        self.file_label.setAlignment(Qt.AlignCenter)
        self.file_label.setWordWrap(True)
        self.file_label.setStyleSheet("padding: 8px;")
        layout.addWidget(self.file_label)

        # 输出目录
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("输出目录:"))
        self.edit_output = QLineEdit()
        self.edit_output.setPlaceholderText("留空则在封包同目录创建 <名称>_unpacked")
        row2.addWidget(self.edit_output, 3)
        self.btn_output = QPushButton("浏览")
        self.btn_output.clicked.connect(self._choose_output)
        row2.addWidget(self.btn_output, 1)
        layout.addLayout(row2)

        # 密钥块
        row3 = QHBoxLayout()
        row3.addWidget(QLabel("密钥块:"))
        self.key_label = QLabel("未加载（仅 Cxdec 加密归档需要）")
        self.key_label.setStyleSheet("color: gray;")
        row3.addWidget(self.key_label, 3)
        self.btn_key = QPushButton("选择…")
        self.btn_key.clicked.connect(self._choose_key)
        row3.addWidget(self.btn_key, 1)
        layout.addLayout(row3)

        # 操作按钮
        row4 = QHBoxLayout()
        self.btn_unpack = QPushButton("开始解包")
        self.btn_unpack.setEnabled(False)
        self.btn_unpack.clicked.connect(self._start_unpack)
        self.btn_unpack.setStyleSheet("font-size: 14px; padding: 8px;")
        row4.addWidget(self.btn_unpack, 2)

        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel_unpack)
        row4.addWidget(self.btn_cancel, 1)
        layout.addLayout(row4)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log)

    # -- 交互 ------------------------------------------------------

    @staticmethod
    def _archive_filter() -> str:
        """从注册表生成文件对话框过滤器，新增引擎时无需改这里。"""
        exts = sorted({
            ext.lower()
            for adapter in default_registry().all()
            for ext in adapter.extensions
        })
        return (
            "视觉小说封包 (" + " ".join(f"*{e}" for e in exts) + ");;所有文件 (*)"
        )

    def _select_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择封包文件", "", self._archive_filter()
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
            self, "选择密钥块文件", "", "密钥块 (*.bin *.dat *.tjs);;所有文件 (*)"
        )
        if not path:
            return
        try:
            self.key_blocks = load_key_file(path)
        except (OSError, ValueError) as e:
            self.key_blocks = None
            self._log(f"[错误] 密钥块加载失败: {e}")
            QMessageBox.critical(self, "密钥块", str(e))
            return
        self.key_label.setText(f"{Path(path).name}（{len(self.key_blocks)} 个 u32）")
        self.key_label.setStyleSheet("")
        self._log(f"已加载密钥块: {Path(path).name}")

    def _on_engine_changed(self):
        # 手动指定引擎时，即使 magic 不符也允许解包
        self._refresh_unpack_enabled()

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if urls:
            self._set_archive(Path(urls[0].toLocalFile()))

    def _set_archive(self, path: Path):
        self.current_archive = path
        self.file_label.setText(str(path))
        self.edit_output.setText(str(path.with_name(f"{path.stem}_unpacked")))

        self.detected = self.orchestrator.registry.detect(path)
        if self.detected:
            self._log(f"已识别引擎: {self.detected.display_name}")
        else:
            self._log(f"[警告] 未识别的引擎: {path.name}（可在上方手动指定）")

        self._refresh_unpack_enabled()

    def _refresh_unpack_enabled(self) -> None:
        """按「已选文件 + (识别成功 或 手动指定引擎)」决定能否解包。"""
        ready = self.current_archive is not None and (
            bool(self.cmb_engine.currentData()) or self.detected is not None
        )
        self.btn_unpack.setEnabled(ready)

    # -- 解包 ------------------------------------------------------

    def _start_unpack(self):
        if not self.current_archive:
            return

        output = self.edit_output.text().strip()
        output_dir = Path(output) if output else self.current_archive.with_name(
            f"{self.current_archive.stem}_unpacked"
        )

        self._set_running(True)
        self.progress.setValue(0)
        self._log(f"开始解包: {self.current_archive.name}")
        self._log(f"输出目录: {output_dir}")

        self.worker = UnpackWorker(
            self.orchestrator,
            self.current_archive,
            output_dir,
            engine=self.cmb_engine.currentData(),
            key=self.key_blocks,
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_finished)
        self.worker.failed.connect(self._on_failed)
        self.worker.cancelled.connect(self._on_cancelled)
        self.worker.start()

    def _cancel_unpack(self):
        if self.worker is not None:
            self.worker.request_cancel()
            self.btn_cancel.setEnabled(False)
            self._log("已请求取消，等待当前文件处理完成…")

    def _on_progress(self, done: int, total: int):
        if total > 0:
            self.progress.setValue(int(done / total * 100))

    def _on_finished(self, result):
        self.progress.setValue(100)
        self._log(f"解包完成: {result.engine_name}")
        self._log(f"输出目录: {result.output_dir}")
        self._log(f"共解出 {result.total} 个文件")
        for kind, cnt in sorted(result.count_by_kind().items(), key=lambda kv: -kv[1]):
            self._log(f"  - {kind.value}: {cnt}")
        for w in result.warnings:
            self._log(f"[警告] {w}")
        self._set_running(False)
        QMessageBox.information(self, "完成", f"解包完成，共 {result.total} 个文件")

    def _on_failed(self, msg: str):
        self._log(f"[错误] {msg}")
        self._set_running(False)
        QMessageBox.critical(self, "错误", msg)

    def _on_cancelled(self):
        self._log("已取消")
        self._set_running(False)

    def _set_running(self, running: bool):
        self.btn_select.setEnabled(not running)
        self.btn_output.setEnabled(not running)
        self.btn_key.setEnabled(not running)
        self.cmb_engine.setEnabled(not running)
        self.btn_cancel.setEnabled(running)
        if running:
            self.btn_unpack.setEnabled(False)
        else:
            self._refresh_unpack_enabled()

    def _log(self, text: str):
        self.log.appendPlainText(text)


def main() -> int:
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
