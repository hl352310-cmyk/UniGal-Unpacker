"""``docs/SINK_BASELINE.md`` 与源码的双向一致性护栏。

1.5.0 迁移把 13 个引擎的落盘语义收敛到 ``OutputSink``，但各适配器的
``progress_base`` / ``progress_on_skip`` / ``progress_on_error`` 开关必须
逐位复刻 v1.4.6。本测试直接解析基线表与源码，防止后续重构或复制粘贴
无意改变对外可观测的进度/失败语义。
"""

from __future__ import annotations

import re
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


def _sink_arg_blocks(path: Path) -> list[str]:
    """按出现顺序返回每个 ``OutputSink(...)`` 调用的实参文本。"""
    text = path.read_text(encoding="utf-8")
    blocks: list[str] = []
    for match in re.finditer(r"OutputSink\(", text):
        depth = 1
        i = match.end()
        while i < len(text) and depth:
            if text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
            i += 1
        blocks.append(text[match.end():i - 1])
    return blocks


def _arg(block: str, key: str, default: str | None = None) -> str | None:
    match = re.search(rf"\b{key}\s*=\s*([^,\s#]+)", block)
    return match.group(1) if match else default


def _unpack_classify_default(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    match = re.search(
        r"def unpack\(.*?classify:\s*bool\s*=\s*(True|False)", text, re.S
    )
    assert match is not None, f"{path} 未找到 unpack(classify=...) 默认值"
    return match.group(1)


def _source_sink_calls() -> Counter[str]:
    calls: Counter[str] = Counter()
    for path in sorted((ROOT / "src" / "unigal" / "engines").glob("*/__init__.py")):
        rel = path.relative_to(ROOT).as_posix()
        for _ in _sink_arg_blocks(path):
            calls[rel] += 1
    return calls


def test_baseline_covers_every_sink_call():
    rows = _baseline_rows()
    documented = Counter()
    for row in rows:
        file, ordinal = row[1].rsplit("#", 1)
        documented[file] += 1
        assert ordinal == str(documented[file]), f"落盘点序号不连续: {row[1]}"

    assert documented == _source_sink_calls()
    assert len(rows) == 14   # 13 个引擎，kirikiri 有两条落盘路径


def test_baseline_matches_source_semantics():
    blocks_by_file: dict[str, list[str]] = {}
    defaults_by_file: dict[str, str] = {}

    for row in _baseline_rows():
        engine, loc, cls_default, sink_cls, base, on_skip, on_error = row
        file, ordinal = loc.rsplit("#", 1)
        path = ROOT / file
        blocks = blocks_by_file.setdefault(file, _sink_arg_blocks(path))
        idx = int(ordinal) - 1
        assert idx < len(blocks), f"源码缺少落盘点 {loc}"
        block = blocks[idx]

        if file not in defaults_by_file:
            defaults_by_file[file] = _unpack_classify_default(path)
        assert defaults_by_file[file] == cls_default, (
            f"{engine} unpack.classify 默认值与基线不符"
        )
        assert _arg(block, "classify") == sink_cls, f"{loc} sink.classify 不符"
        assert _arg(block, "progress_base", "?") == base, f"{loc} progress_base 不符"
        assert _arg(block, "progress_on_skip", "?") == on_skip, (
            f"{loc} progress_on_skip 不符"
        )

        # 带 * 的条目必须确认源码未显式传该开关（取 OutputSink 默认 False）
        if on_error.endswith("*"):
            assert _arg(block, "progress_on_error") is None, (
                f"{loc} 基线标注使用默认值，源码却显式设置"
            )
            assert on_error[:-1] == "False"
        else:
            assert _arg(block, "progress_on_error", "?") == on_error, (
                f"{loc} progress_on_error 不符"
            )


def test_classify_defaults_match_documented_inconsistency():
    """CHANGELOG 记录的 9 True / 4 False 分布是冻结行为，不得无意改动。"""
    by_engine = {row[0]: row[2] for row in _baseline_rows()}
    assert len(by_engine) == 13
    assert Counter(by_engine.values()) == {"True": 9, "False": 4}
