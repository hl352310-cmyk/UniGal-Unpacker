"""``docs/SINK_BASELINE.md`` 历史快照的结构完整性护栏。

该文件记录 v1.4.6（1.5.0 迁移前）13 个引擎 / 14 处落点的可观测语义，
自 1.6.0 起仅作历史对照，不再与当前源码比对。现行统一契约见
``docs/SINK_CONTRACT.md`` 与 ``tests/test_sink_contract.py``。
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "docs" / "SINK_BASELINE.md"


def _baseline_rows() -> list[list[str]]:
    rows: list[list[str]] = []
    for line in BASELINE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| "):
            continue
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if len(cells) != 7 or cells[0] == "引擎" or cells[1].startswith("---"):
            continue
        rows.append(cells)
    return rows


def test_baseline_snapshot_structure_intact():
    rows = _baseline_rows()
    assert len(rows) == 14
    by_engine = {row[0]: row[2] for row in rows}
    assert len(by_engine) == 13
    assert Counter(by_engine.values()) == {"True": 9, "False": 4}
    assert all(row[3] in ("classify", "False") for row in rows)
    assert all(row[4] in ("0", "1") for row in rows)
    assert all(row[5] in ("True", "False") for row in rows)
    assert all(row[6].rstrip("*") in ("True", "False") for row in rows)


def test_baseline_points_to_contract():
    text = BASELINE.read_text(encoding="utf-8")
    assert "历史对照" in text
    assert "docs/SINK_CONTRACT.md" in text
