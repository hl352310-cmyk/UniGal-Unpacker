"""GUI 端到端冒烟测试：从「选中封包」一路跑到「历史记录落库」。

与 ``test_gui.py`` 的分工：
- ``test_gui.py`` 校验控件状态与单个单元（识别、禁用、过滤器）；
- 本模块校验**完整链路**：MainWindow → UnpackWorker(QThread) → Orchestrator
  → 适配器 → 信号回投主线程 → 历史/进度/按钮状态。

用户近期报的 GUI bug（取消按钮偏移、历史页空壳、进度百分比位置、批量进度卡
50%）都发生在「跨线程信号 + 界面状态复位」这条链上，只有端到端跑一遍才能
拦住回归。

所有用例均使用 ``build_xp3`` 生成的合成封包，不依赖真实游戏文件；
``QT_QPA_PLATFORM=offscreen`` 保证在无显示环境下也能跑。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6", reason="GUI 测试需要 PySide6")

try:
    from PySide6.QtCore import QObject, QSettings, Signal, Slot
    from PySide6.QtWidgets import QApplication

    from unigal.gui.app import MainWindow, UnpackWorker
except ImportError as _e:  # pragma: no cover - 取决于宿主系统的图形库
    # Linux runner 缺 libEGL.so.1 等系统库时，PySide6 包存在但导入失败。
    pytest.skip(f"PySide6 依赖的系统库缺失: {_e}", allow_module_level=True)

from test_orchestrator import build_xp3  # noqa: E402

#: worker 是后台线程，正常解包远小于此值；超时即判定线程卡死而非测试抖动
WORKER_TIMEOUT_MS = 60_000
#: 排空跨线程信号的轮数。worker 先在 run() 里 emit，再退出线程，
#: 因此 wait() 返回后所有信号必然已入队，少量 processEvents 即可取完。
PUMP_ROUNDS = 8


# --------------------------------------------------------------------------
# 夹具
# --------------------------------------------------------------------------
@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def no_animations(monkeypatch):
    """关掉动效。

    进度条是 ``QPropertyAnimation(value)`` 补间的，断言会读到中间值
    （实测断言 100 时读到 53）。这里走产品的「减少动画」分支：
    ``anim_duration()`` 返回 0 时 ``_on_progress`` 直接 ``setValue``。
    """
    from unigal.gui import theme

    monkeypatch.setattr(theme, "anim_duration", lambda ms, app=None: 0)


@pytest.fixture
def window(qapp, tmp_path: Path):
    """构造主窗口，并把 QSettings 换成临时 ini 文件。

    隔离设置有两个目的：
    1. 不污染开发机 / CI 上真实的 ``UniGal-Unpacker/Desktop`` 配置；
    2. ``notify_on_complete`` 必须关掉 —— 完成时弹的 QMessageBox 在
       offscreen 下会一直阻塞等待用户点击。
    """
    win = MainWindow()
    win.settings = QSettings(
        str(tmp_path / "gui-settings.ini"), QSettings.Format.IniFormat
    )
    win.settings.setValue("notify_on_complete", "false")
    win.settings.setValue("progress_percent_position", "side")
    win.settings.setValue("log_timestamp", "false")
    # HistoryPage 在 MainWindow() 构造时就已经用真实 QSettings 读过一次历史，
    # 因此开发机上存在历史记录时，「空状态卡片」断言会失败。替换 settings
    # 后必须重新 refresh，让历史页改用这个空的临时配置。
    win.history_page.refresh()
    yield win
    win._set_running(False)          # 停掉 busy 动画定时器
    win.worker = None                # 避免 fixture 收尾时线程仍在跑
    win.close()
    qapp.processEvents()


@pytest.fixture
def xp3(tmp_path: Path) -> Path:
    """两个条目的最小未加密 XP3（scenario/ + voice/）。"""
    p = tmp_path / "data.xp3"
    p.write_bytes(
        build_xp3([("scenario/a.ks", b"*start"), ("voice/v.ogg", b"OggS")])
    )
    return p


class _ProgressSpy(QObject):
    """记录 worker.progress 信号；挂在主线程，保证槽在主线程执行。"""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[int, int]] = []
        self.attached = False

    @Slot(int, int)
    def on_progress(self, done: int, total: int) -> None:
        self.calls.append((done, total))


def run_unpack(window, qapp, timeout_ms: int = WORKER_TIMEOUT_MS) -> None:
    """触发解包并等到 worker 线程结束、信号全部回投主线程。

    直接在测试里 ``pytest.raises`` 的写法不能用：worker 把异常转成
    ``failed`` 信号，所以这里断言「没有失败信号」比等超时更清楚。
    """
    failures: list[str] = []
    window._start_unpack()
    worker = window.worker
    assert isinstance(worker, UnpackWorker), "解包启动后必须存在 worker 线程"
    worker.failed.connect(failures.append)

    assert worker.wait(timeout_ms), "worker 线程超时未结束"
    for _ in range(PUMP_ROUNDS):
        qapp.processEvents()

    assert not failures, f"解包失败: {failures}"


# --------------------------------------------------------------------------
# 用例：单封包全链路
# --------------------------------------------------------------------------
class TestSingleArchiveSmoke:
    def test_unpack_writes_history_record(self, window, qapp, xp3, tmp_path):
        """端到端：选中封包 → 触发解包 → 等待完成 → 历史记录字段正确。"""
        out = tmp_path / "out"
        window._set_archive(xp3)
        window.edit_output.setText(str(out))
        assert window.btn_unpack.isEnabled(), "已识别封包时应允许开始"

        run_unpack(window, qapp)

        # 产物真的落盘了（分类到子目录）
        assert (out / "scenario" / "a.ks").read_bytes() == b"*start"

        history = window._load_history()
        assert len(history) == 1, f"应有且仅有一条历史，实际 {history}"
        record = history[0]
        assert record["source"] == str(xp3), "source 必须等于封包路径"
        assert record["files"] > 0
        assert record["engine"] == "Kirikiri"
        assert record["output"] == str(out)
        assert record["batch"] is False
        assert record["time"], "历史记录必须带时间戳"

    def test_history_page_repaints_after_unpack(self, window, qapp, xp3, tmp_path):
        """历史页不能是空壳：有记录后空状态卡片隐藏、列表可见。"""
        assert window.history_page.empty_card.isHidden() is False, (
            "解包前历史页应显示空状态卡片"
        )
        window._set_archive(xp3)
        window.edit_output.setText(str(tmp_path / "out"))

        run_unpack(window, qapp)

        assert window.history_page.empty_card.isHidden() is True
        assert window.history_page.scroll.isHidden() is False
        assert window.history_page.btn_clear.isEnabled() is True
        # 列表里除尾部 stretch 外至少有一张记录卡片
        assert window.history_page.list_layout.count() > 1

    def test_progress_callback_fires_through_signal(self, window, qapp, xp3, tmp_path):
        """worker.progress 信号至少回投一次，且最后一次是满进度。"""
        spy = _ProgressSpy()
        real_unpack = window.orchestrator.unpack

        def unpack_with_spy(*args, **kwargs):
            # 在真正开始解包之前挂上监听：worker 线程此时已存在，
            # 保证不会漏掉任何一次 progress（避免「连完就已结束」的竞态）。
            if not spy.attached:
                window.worker.progress.connect(spy.on_progress)
                spy.attached = True
            return real_unpack(*args, **kwargs)

        window.orchestrator.unpack = unpack_with_spy
        window._set_archive(xp3)
        window.edit_output.setText(str(tmp_path / "out"))

        run_unpack(window, qapp)

        assert spy.attached, "orchestrator.unpack 未被调用，解包链路断了"
        assert spy.calls, "progress 回调一次都没触发"
        done, total = spy.calls[-1]
        assert total > 0
        assert done == total, f"最后一次进度不是满进度: {done}/{total}"
        assert window.progress.value() == 100

    def test_buttons_restored_after_unpack(self, window, qapp, xp3, tmp_path):
        """完成后 btn_unpack 重新可用、btn_cancel 回到禁用。"""
        window._set_archive(xp3)
        window.edit_output.setText(str(tmp_path / "out"))

        run_unpack(window, qapp)

        assert window.btn_unpack.text() == "开始解包", "运行态文案未复位"
        assert window.btn_unpack.isEnabled()
        assert not window.btn_cancel.isEnabled()
        # 其余输入控件也要解锁，否则用户没法接着选下一个包
        assert window.btn_select.isEnabled()
        assert window.cmb_engine.isEnabled()

    def test_percent_label_follows_progress(self, window, qapp, xp3, tmp_path):
        """百分比标签跟随进度变化（用户报过位置/数值不同步）。"""
        window._set_archive(xp3)
        window.edit_output.setText(str(tmp_path / "out"))

        window._on_progress(1, 4)
        assert window.lbl_percent.text() == "25%"
        window._on_progress(4, 4)
        assert window.lbl_percent.text() == "100%"
        # 非法 total 不应改变标签，也不应抛异常
        window._on_progress(1, 0)
        assert window.lbl_percent.text() == "100%"


# --------------------------------------------------------------------------
# 用例：批量扫描链路
# --------------------------------------------------------------------------
class TestBatchSmoke:
    def test_folder_scan_records_batch_history(self, window, qapp, tmp_path):
        """文件夹批量扫描：两包都解出，历史标记 batch=True。"""
        folder = tmp_path / "game"
        folder.mkdir()
        for name in ("one.xp3", "two.xp3"):
            (folder / name).write_bytes(
                build_xp3([(f"scenario/{name}.ks", b"*start")])
            )

        out = tmp_path / "out"
        window._set_archive(folder)
        window.edit_output.setText(str(out))
        assert window.batch_mode is True

        run_unpack(window, qapp)

        history = window._load_history()
        assert len(history) == 1
        record = history[0]
        assert record["batch"] is True
        assert record["source"] == str(folder)
        assert record["files"] == 2, f"两个包各 1 个文件，实际 {record['files']}"
        assert "批量扫描" in record["engine"]

    def test_batch_progress_reaches_full(self, window, qapp, tmp_path):
        """批量进度映射到 0..1000 全局刻度，不能停在中间（卡 50% 的回归）。"""
        folder = tmp_path / "game"
        folder.mkdir()
        for name in ("one.xp3", "two.xp3"):
            (folder / name).write_bytes(
                build_xp3([(f"scenario/{name}.ks", b"*start")])
            )
        window._set_archive(folder)
        window.edit_output.setText(str(tmp_path / "out"))

        spy = _ProgressSpy()
        real_scan = None

        def scan_with_spy(archive_path, output_dir, registry, **kwargs):
            if not spy.attached:
                window.worker.progress.connect(spy.on_progress)
                spy.attached = True
            return real_scan(archive_path, output_dir, registry, **kwargs)

        import unigal.core.batch as batch_mod

        real_scan = batch_mod.scan_unpack
        batch_mod.scan_unpack = scan_with_spy
        try:
            run_unpack(window, qapp)
        finally:
            batch_mod.scan_unpack = real_scan

        assert spy.calls, "批量模式下 progress 一次都没触发"
        done, total = spy.calls[-1]
        assert done == total > 0, f"批量进度未走满: {done}/{total}"
        assert window.progress.value() == 100


# --------------------------------------------------------------------------
# 用例：取消与状态机
# --------------------------------------------------------------------------
class TestCancelSmoke:
    def test_cancel_requests_worker_and_disables_button(self, window):
        """点取消：把请求转给 worker，并立刻禁用取消按钮防止连点。"""

        class _FakeWorker:
            def __init__(self) -> None:
                self.cancel_requested = False

            def request_cancel(self) -> None:
                self.cancel_requested = True

        fake = _FakeWorker()
        window.worker = fake
        window._set_running(True)
        assert window.btn_cancel.isEnabled()

        window._cancel_unpack()

        assert fake.cancel_requested is True
        assert not window.btn_cancel.isEnabled(), "取消按钮应被禁用，避免重复请求"
        assert "取消" in window.log.toPlainText()

    def test_cancel_without_worker_is_noop(self, window):
        """没有 worker 时点取消不能崩（按钮本应禁用，但双击等竞态存在）。"""
        window.worker = None
        window._cancel_unpack()  # 不应抛异常

    def test_cancelled_signal_restores_idle_state(self, window, xp3):
        """worker 发 cancelled 后界面回到空闲态。"""
        window._set_archive(xp3)
        window._set_running(True)
        assert not window.btn_unpack.isEnabled()

        window._on_cancelled()

        assert window.btn_unpack.isEnabled()
        assert not window.btn_cancel.isEnabled()
        assert "已取消" in window.log.toPlainText()
