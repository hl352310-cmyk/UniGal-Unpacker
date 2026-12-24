"""GUI 层测试（无头模式运行）。

通过 ``QT_QPA_PLATFORM=offscreen`` 在无显示环境下构造窗口，
只验证逻辑与状态，不做像素比对。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests._samples import sample_root

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6", reason="GUI 测试需要 PySide6")

try:
    from PySide6.QtWidgets import QApplication  # noqa: E402

    from unigal.gui.app import MainWindow, UnpackWorker  # noqa: E402
except ImportError as _e:
    # Linux runner 缺 libEGL.so.1 等系统库时，PySide6 包存在但导入失败。
    # 优雅跳过整个模块，不要让收集阶段 ImportError 弄挂整个 test run。
    pytest.skip(f"PySide6 依赖的系统库缺失: {_e}", allow_module_level=True)

from test_orchestrator import build_xp3  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def window(qapp):
    win = MainWindow()
    yield win
    win.close()


@pytest.fixture
def xp3(tmp_path: Path) -> Path:
    p = tmp_path / "data.xp3"
    p.write_bytes(build_xp3([("scenario/a.ks", b"*start"), ("voice/v.ogg", b"OggS")]))
    return p


class TestMainWindow:
    def test_engine_combo_has_auto_plus_all_engines(self, window):
        labels = [window.cmb_engine.itemText(i) for i in range(window.cmb_engine.count())]
        assert labels[0] == "自动识别"
        assert any("Kirikiri" in s for s in labels)
        assert any("YU-RIS" in s for s in labels)

    def test_starts_with_unpack_disabled(self, window):
        assert not window.btn_unpack.isEnabled()
        assert not window.btn_cancel.isEnabled()

    def test_recognized_archive_enables_unpack(self, window, xp3):
        window._set_archive(xp3)
        assert window.detected is not None
        assert window.btn_unpack.isEnabled()

    def test_output_dir_prefilled(self, window, xp3):
        window._set_archive(xp3)
        assert window.edit_output.text().endswith("data_unpacked")

    def test_unrecognized_archive_disables_unpack(self, window, tmp_path):
        junk = tmp_path / "junk.bin"
        junk.write_bytes(b"\x00" * 16)
        window._set_archive(junk)
        assert window.detected is None
        assert not window.btn_unpack.isEnabled()

    def test_forced_engine_rescues_unrecognized(self, window, tmp_path):
        junk = tmp_path / "junk.xp3"
        junk.write_bytes(b"\x00" * 16)
        window._set_archive(junk)
        assert not window.btn_unpack.isEnabled()

        idx = next(
            i
            for i in range(window.cmb_engine.count())
            if window.cmb_engine.itemData(i) == "kirikiri"
        )
        window.cmb_engine.setCurrentIndex(idx)
        assert window.btn_unpack.isEnabled()

    def test_file_filter_covers_all_registered_extensions(self, window):
        """过滤器由注册表生成，新增引擎时 GUI 自动跟上。"""
        from unigal import default_registry

        flt = window._archive_filter()
        for adapter in default_registry().all():
            for ext in adapter.extensions:
                assert f"*{ext.lower()}" in flt, f"{adapter.engine_id} 的 {ext} 缺失"
        assert flt.endswith(";;所有文件 (*)")


class TestUnpackWorker:
    def test_worker_emits_result(self, qapp, xp3, tmp_path):
        from unigal import default_registry
        from unigal.core.orchestrator import Orchestrator

        out = tmp_path / "out"
        worker = UnpackWorker(Orchestrator(default_registry()), xp3, out)

        results = []
        worker.finished_ok.connect(results.append)

        worker.run()  # 同步执行，避免线程调度带来的不确定性

        assert len(results) == 1
        assert results[0].total == 2
        assert (out / "scenario" / "a.ks").exists()

    def test_worker_reports_failure(self, qapp, tmp_path):
        from unigal import default_registry
        from unigal.core.orchestrator import Orchestrator

        junk = tmp_path / "junk.bin"
        junk.write_bytes(b"\x00" * 16)
        worker = UnpackWorker(Orchestrator(default_registry()), junk, tmp_path / "out")

        errors = []
        worker.failed.connect(errors.append)
        worker.run()

        assert errors

    def test_cancel_before_start(self, qapp, xp3, tmp_path):
        from unigal import default_registry
        from unigal.core.orchestrator import Orchestrator

        worker = UnpackWorker(
            Orchestrator(default_registry()), xp3, tmp_path / "out"
        )
        worker.request_cancel()

        cancelled = []
        worker.cancelled.connect(lambda: cancelled.append(True))
        worker.run()

        assert cancelled


class TestBatchGui:
    def test_folder_enables_batch_mode(self, window, tmp_path):
        folder = tmp_path / "game"
        folder.mkdir()
        window._set_archive(folder)
        assert window.batch_mode is True
        assert window.btn_unpack.isEnabled()
        assert "批量扫描" in window.file_label.text()

    def test_zip_enables_batch_mode(self, window, tmp_path):
        import zipfile
        z = tmp_path / "game.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("readme.txt", "x")
        window._set_archive(z)
        assert window.batch_mode is True
        assert window.btn_unpack.isEnabled()

    def test_single_archive_stays_single_mode(self, window, xp3):
        window._set_archive(xp3)
        assert window.batch_mode is False

    def test_organize_checkbox_defaults_on(self, window):
        assert window.chk_organize.isChecked()

    def test_worker_batch_emits_report(self, qapp, tmp_path):
        import shutil
        from unigal import default_registry
        from unigal.core.orchestrator import Orchestrator

        src = tmp_path / "game"
        src.mkdir()
        for p in [
            sample_root("") / "グリザイアの果実/config.int",
            sample_root("") / "【PC】SPRB/koe/z0002.ovk",
        ]:
            if not p.exists():
                pytest.skip("本机缺样本")
            shutil.copy(p, src / p.name)

        worker = UnpackWorker(
            Orchestrator(default_registry()), src, tmp_path / "out",
            batch=True, organize_by_kind=True,
        )
        reports = []
        worker.batch_finished.connect(reports.append)
        worker.run()

        assert len(reports) == 1
        rep = reports[0]
        assert rep.archives_found == 2
        assert len(rep.results) == 2
        assert (tmp_path / "out" / "config" / "other").is_dir()


@pytest.fixture
def isolated_window(qapp, tmp_path):
    """把 QSettings 换成临时 ini，避免读写开发机/CI 上的真实配置。"""
    from PySide6.QtCore import QSettings

    win = MainWindow()
    win.settings = QSettings(
        str(tmp_path / "settings.ini"), QSettings.Format.IniFormat
    )
    yield win
    win._set_running(False)
    win.close()
    qapp.processEvents()


class TestSettingsDialog:
    def test_max_extract_bytes_from_ini(self, qapp, tmp_path):
        from PySide6.QtCore import QSettings

        from unigal.gui.app import SettingsDialog

        s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        s.setValue("max_extract_gb", 2.5)
        assert SettingsDialog._max_bytes_from_settings(s) == int(2.5 * 1024**3)

    def test_zero_means_unlimited(self, qapp, tmp_path):
        from PySide6.QtCore import QSettings

        from unigal.gui.app import SettingsDialog

        s = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
        s.setValue("max_extract_gb", 0)
        assert SettingsDialog._max_bytes_from_settings(s) == 0

    def test_dialog_saves_both_settings(self, qapp, tmp_path, monkeypatch):
        """点「确定」后两个设置项都要落到 QSettings（漏存 = 用户设置丢失）。"""
        from PySide6.QtCore import QSettings

        from unigal.gui import app as app_mod

        # 对话框自己会 new 一个 QSettings，这里把它指到临时 ini
        real_settings = QSettings

        def factory(*_a, **_kw):
            return real_settings(
                str(tmp_path / "dialog.ini"), real_settings.Format.IniFormat
            )

        monkeypatch.setattr("PySide6.QtCore.QSettings", factory)
        dlg = app_mod.SettingsDialog()
        dlg.spin_max.setValue(1.5)
        dlg.spin_group.setValue(120)
        dlg._save()

        check = real_settings(str(tmp_path / "dialog.ini"),
                              real_settings.Format.IniFormat)
        assert float(check.value("max_extract_gb")) == 1.5
        assert int(check.value("group_threshold")) == 120
        assert dlg.max_extract_bytes == int(1.5 * 1024**3)


class TestHistoryStorage:
    def test_corrupt_history_json_returns_empty(self, isolated_window):
        isolated_window.settings.setValue("unpack_history", "{not json")
        assert isolated_window._load_history() == []

    def test_history_is_not_a_list(self, isolated_window):
        isolated_window.settings.setValue("unpack_history", '{"a": 1}')
        assert isolated_window._load_history() == []

    def test_same_source_and_output_updates_in_place(self, isolated_window):
        """同源同输出重复解包只保留一条（否则历史会被垃圾记录刷屏）。"""
        w = isolated_window
        w._record_history("D:/a.xp3", engine="Kirikiri", files=3, output="D:/o")
        w._record_history("D:/a.xp3", engine="Kirikiri", files=9, output="D:/o")

        items = w._load_history()
        assert len(items) == 1
        assert items[0]["files"] == 9, "重复记录应更新数量而不是追加"

    def test_newest_record_first(self, isolated_window):
        w = isolated_window
        w._record_history("D:/a.xp3", engine="A", files=1, output="D:/o1")
        w._record_history("D:/b.xp3", engine="B", files=1, output="D:/o2")
        assert [i["source"] for i in w._load_history()] == ["D:/b.xp3", "D:/a.xp3"]

    def test_history_capped_at_50(self, isolated_window):
        w = isolated_window
        for i in range(60):
            w._record_history(f"D:/a{i}.xp3", engine="A", files=1, output=f"D:/o{i}")
        assert len(w._load_history()) == 50


class TestRecentFiles:
    def test_records_most_recent_first_and_dedupes(self, isolated_window, xp3):
        w = isolated_window
        w._set_archive(xp3)
        assert w._recent_files()[0] == str(xp3)

        w._set_archive(xp3)          # 同一个文件不应该出现两次
        assert w._recent_files().count(str(xp3)) == 1

    def _row_of(self, window, path) -> int:
        combo = window.workbench.cmb_recent
        return next(
            i for i in range(combo.count()) if combo.itemData(i) == str(path)
        )

    def test_open_recent_ignores_placeholder_row(self, isolated_window, xp3,
                                                 tmp_path):
        w = isolated_window
        other = tmp_path / "other.xp3"
        other.write_bytes(xp3.read_bytes())
        w._set_archive(xp3)
        w._set_archive(other)

        w._open_recent(0)            # 第 0 行是「最近文件…」占位
        assert w.current_archive == other, "占位行不应该触发切换"

    def test_open_recent_switches_archive(self, isolated_window, xp3, tmp_path):
        w = isolated_window
        other = tmp_path / "other.xp3"
        other.write_bytes(xp3.read_bytes())
        w._set_archive(xp3)
        w._set_archive(other)

        w._open_recent(self._row_of(w, xp3))
        assert w.current_archive == xp3

    def test_open_recent_skips_deleted_file(self, isolated_window, xp3, tmp_path):
        w = isolated_window
        other = tmp_path / "other.xp3"
        other.write_bytes(xp3.read_bytes())
        w._set_archive(xp3)
        w._set_archive(other)
        row = self._row_of(w, other)
        other.unlink()

        w._open_recent(row)
        assert w.current_archive == other, "文件已删除时不应切换（也不应崩）"
