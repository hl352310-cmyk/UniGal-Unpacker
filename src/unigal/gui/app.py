"""PySide6 图形界面：面向解包流程的桌面应用。

功能：
- 拖拽/选择归档文件（.ypf / .xp3 等）
- 自动识别引擎
- 一键解包
- 展示分类结果与日志

运行：python -m unigal.gui.app
依赖：pip install "unigal-unpacker[gui]"
"""

from __future__ import annotations

import sys
from pathlib import Path

from unigal import __version__, default_registry
from unigal.core.orchestrator import Orchestrator, UnpackerError


def _load_qt():
    try:
        from PySide6.QtCore import Qt, QThread, Signal
        from PySide6.QtGui import QDragEnterEvent, QDropEvent
        from PySide6.QtWidgets import (
            QApplication,
            QFileDialog,
            QHBoxLayout,
            QLabel,
            QMainWindow,
            QMessageBox,
            QPlainTextEdit,
            QProgressBar,
            QPushButton,
            QVBoxLayout,
            QWidget,
        )
        return (
            Qt, QThread, Signal, QDragEnterEvent, QDropEvent,
            QApplication, QFileDialog, QHBoxLayout, QLabel,
            QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
            QPushButton, QVBoxLayout, QWidget,
        )
    except ImportError as e:  # pragma: no cover
        raise SystemExit(
            "未安装 PySide6。请执行: pip install \"unigal-unpacker[gui]\""
        ) from e


class UnpackWorker(QThread):
    """后台解包线程，避免阻塞界面。"""

    progress = Signal(int, int)     # (done, total)
    finished_ok = Signal(object)    # UnpackResult
    failed = Signal(str)            # 错误信息

    def __init__(self, orchestrator, archive_path, output_dir, parent=None):
        super().__init__(parent)
        self.orchestrator = orchestrator
        self.archive_path = archive_path
        self.output_dir = output_dir

    def run(self):
        try:
            result = self.orchestrator.unpack(
                self.archive_path,
                self.output_dir,
                classify=True,
                progress=self.progress.emit,
            )
            self.finished_ok.emit(result)
        except UnpackerError as e:
            self.failed.emit(str(e))
        except Exception as e:  # 兜底，避免线程静默崩溃
            self.failed.emit(f"未预期错误: {e}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"UniGal-Unpacker v{__version__}")
        self.resize(640, 520)
        self.setAcceptDrops(True)

        self.orchestrator = Orchestrator(default_registry())
        self.worker = None
        self.current_archive: Path | None = None

        self._build_ui()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # 标题
        title = QLabel("拖入封包文件，或点击按钮选择")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 16px; padding: 10px;")
        layout.addWidget(title)

        # 引擎列表
        engines = self.orchestrator.registry.all()
        engine_text = "已注册引擎: " + "、".join(
            f"{a.display_name}({a.engine_id})" for a in engines
        )
        engine_label = QLabel(engine_text)
        engine_label.setAlignment(Qt.AlignCenter)
        engine_label.setStyleSheet("color: gray;")
        layout.addWidget(engine_label)

        # 文件选择按钮
        btn_row = QHBoxLayout()
        self.btn_select = QPushButton("选择封包文件")
        self.btn_select.clicked.connect(self._select_file)
        btn_row.addWidget(self.btn_select)
        layout.addLayout(btn_row)

        # 当前文件
        self.file_label = QLabel("未选择文件")
        self.file_label.setAlignment(Qt.AlignCenter)
        self.file_label.setWordWrap(True)
        self.file_label.setStyleSheet("padding: 8px;")
        layout.addWidget(self.file_label)

        # 解包按钮
        self.btn_unpack = QPushButton("开始解包")
        self.btn_unpack.setEnabled(False)
        self.btn_unpack.clicked.connect(self._start_unpack)
        self.btn_unpack.setStyleSheet("font-size: 14px; padding: 8px;")
        layout.addWidget(self.btn_unpack)

        # 进度条
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        # 日志区
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log)

    # -- 文件选择与拖拽 -------------------------------------------

    def _select_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择封包文件", "", "视觉小说封包 (*.ypf *.xp3 *.rpa);;所有文件 (*)"
        )
        if path:
            self._set_archive(Path(path))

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
        adapter = self.orchestrator.registry.detect(path)
        if adapter:
            self._log(f"已识别引擎: {adapter.display_name}")
            self.btn_unpack.setEnabled(True)
        else:
            self._log(f"[警告] 未识别的引擎: {path.name}")
            self.btn_unpack.setEnabled(False)

    # -- 解包 ------------------------------------------------------

    def _start_unpack(self):
        if not self.current_archive:
            return
        self.btn_unpack.setEnabled(False)
        self.btn_select.setEnabled(False)
        self.progress.setValue(0)
        self._log(f"开始解包: {self.current_archive.name}")

        output_dir = self.current_archive.with_name(
            f"{self.current_archive.stem}_unpacked"
        )

        self.worker = UnpackWorker(
            self.orchestrator, self.current_archive, output_dir
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_finished)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_progress(self, done: int, total: int):
        if total > 0:
            self.progress.setValue(int(done / total * 100))

    def _on_finished(self, result):
        self.progress.setValue(100)
        self._log(f"解包完成: {result.engine_name}")
        self._log(f"输出目录: {result.output_dir}")
        self._log(f"共解出 {result.total} 个文件")
        counts = result.count_by_kind()
        for kind, cnt in counts.items():
            self._log(f"  - {kind.value}: {cnt}")
        self._reset_buttons()
        QMessageBox.information(self, "完成", f"解包完成，共 {result.total} 个文件")

    def _on_failed(self, msg: str):
        self._log(f"[错误] {msg}")
        self._reset_buttons()
        QMessageBox.critical(self, "错误", msg)

    def _reset_buttons(self):
        self.btn_unpack.setEnabled(True)
        self.btn_select.setEnabled(True)

    def _log(self, text: str):
        self.log.appendPlainText(text)


def main() -> int:
    (
        Qt, QThread, Signal, QDragEnterEvent, QDropEvent,
        QApplication, QFileDialog, QHBoxLayout, QLabel,
        QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
        QPushButton, QVBoxLayout, QWidget,
    ) = _load_qt()

    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
