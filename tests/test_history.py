"""解包历史持久化与历史页渲染测试。"""

from __future__ import annotations

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6", reason="GUI 测试需要 PySide6")

try:
    from PySide6.QtWidgets import QApplication  # noqa: E402
    from PySide6.QtCore import QSettings  # noqa: E402
except ImportError as _e:  # Linux 缺 libEGL 等系统库
    pytest.skip(f"PySide6 依赖的系统库缺失: {_e}", allow_module_level=True)

from unigal.gui.pages.history import HistoryPage  # noqa: E402


class _FakeController:
    def __init__(self, settings):
        self.settings = settings
        self.nav = self

    def setCurrentRow(self, row):
        self.row = row

    def _load_history(self):
        try:
            data = json.loads(str(self.settings.value("unpack_history", "[]")))
            return data if isinstance(data, list) else []
        except (ValueError, TypeError):
            return []


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class TestHistoryPersistence:
    def test_record_and_load(self, app, tmp_path):
        s = QSettings(str(tmp_path / "test.ini"), QSettings.IniFormat)
        ctrl = _FakeController(s)
        page = HistoryPage(ctrl)

        # 模拟 app.py 的 _record_history 写入格式
        records = [{
            "time": "2026-12-02 21:00:00",
            "source": "D:/game/data.xp3",
            "engine": "Kirikiri",
            "files": 100,
            "output": "D:/out",
            "batch": False,
        }]
        s.setValue("unpack_history", json.dumps(records, ensure_ascii=False))
        page.refresh()

        assert ctrl._load_history() == records
        assert page.empty_card.isHidden()
        assert not page.scroll.isHidden()
        assert page.list_layout.count() - 1 == 1  # 减去尾部 stretch

    def test_empty_state(self, app, tmp_path):
        s = QSettings(str(tmp_path / "empty.ini"), QSettings.IniFormat)
        page = HistoryPage(_FakeController(s))
        assert not page.empty_card.isHidden()
        assert page.scroll.isHidden()

    def test_clear(self, app, tmp_path):
        s = QSettings(str(tmp_path / "clear.ini"), QSettings.IniFormat)
        s.setValue("unpack_history", json.dumps([{
            "time": "x", "source": "y", "engine": "z",
            "files": 1, "output": "w", "batch": False,
        }]))
        page = HistoryPage(_FakeController(s))
        page._clear_history()
        assert not page.empty_card.isHidden()
        assert s.value("unpack_history") == "[]"
