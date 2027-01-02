"""``docs/SINK_CONTRACT.md`` 与源码的双向一致性护栏（1.6.0 统一语义）。

1.6.0 消除了 1.5.x 各引擎在 ``classify`` 默认值、进度开关与失败计数上的
历史不一致。本测试解析契约表并与 13 个适配器 / 14 处落盘点的源码逐项比对，
保证后续改动不会重新引入分歧。
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from unigal.core.models import UnpackResult
from unigal.core.sink import OutputSink

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "docs" / "SINK_CONTRACT.md"


def _contract_rows() -> list[list[str]]:
    rows: list[list[str]] = []
    for line in CONTRACT.read_text(encoding="utf-8").splitlines():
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


def _adapter_paths() -> list[Path]:
    return sorted((ROOT / "src" / "unigal" / "engines").glob("*/__init__.py"))


def _source_sink_calls() -> Counter[str]:
    calls: Counter[str] = Counter()
    for path in _adapter_paths():
        calls[path.relative_to(ROOT).as_posix()] += len(_sink_arg_blocks(path))
    return calls


def test_contract_covers_every_sink_call():
    rows = _contract_rows()
    documented: Counter[str] = Counter()
    for row in rows:
        file, ordinal = row[1].rsplit("#", 1)
        documented[file] += 1
        assert ordinal == str(documented[file]), f"落盘点序号不连续: {row[1]}"

    assert documented == _source_sink_calls()
    assert len(rows) == 14
    assert len({row[0] for row in rows}) == 13


def test_contract_matches_source_semantics():
    blocks_by_file: dict[str, list[str]] = {}
    defaults_by_file: dict[str, str] = {}

    for engine, loc, cls_default, sink_cls, base, on_skip, on_error in _contract_rows():
        file, ordinal = loc.rsplit("#", 1)
        path = ROOT / file
        blocks = blocks_by_file.setdefault(file, _sink_arg_blocks(path))
        block = blocks[int(ordinal) - 1]

        if file not in defaults_by_file:
            defaults_by_file[file] = _unpack_classify_default(path)
        assert defaults_by_file[file] == cls_default == "True", (
            f"{engine} unpack.classify 默认值必须为 True"
        )
        assert _arg(block, "classify") == sink_cls == "classify", (
            f"{loc} sink.classify 必须透传 classify"
        )
        assert _arg(block, "progress_base", "?") == base == "1", (
            f"{loc} progress_base 必须为 1"
        )
        assert _arg(block, "progress_on_skip", "?") == on_skip == "True", (
            f"{loc} progress_on_skip 必须为 True"
        )
        assert _arg(block, "progress_on_error", "?") == on_error == "True", (
            f"{loc} progress_on_error 必须为 True"
        )


def test_every_adapter_sets_output_dir_and_has_classification():
    for path in _adapter_paths():
        text = path.read_text(encoding="utf-8")
        assert "result.output_dir = output_dir" in text, f"{path} 未设置 output_dir"
        assert (
            "classifier=" in text or re.search(r"kind=ResourceKind\..*if classify", text)
        ), f"{path} 缺少分类实现"
        assert not re.search(r"enumerate\([^)]*,\s*1\)", text), (
            f"{path} 迭代从 1 起，与 progress_base=1 冲突"
        )


def test_unified_fail_ticks_and_counts():
    """统一开关下 fail 既计 failed 又推进进度，保证进度终值可达 total。"""
    result = UnpackResult(archive_path=Path("a.pak"), engine_name="test")
    ticks: list[tuple[int, int]] = []
    sink = OutputSink(
        Path("out"),
        result,
        classify=True,
        progress=lambda done, total: ticks.append((done, total)),
        total=3,
        progress_base=1,
        progress_on_skip=True,
        progress_on_error=True,
    )
    sink.skip(0)
    sink.fail(1, "失败 1")
    sink.tick(2)

    assert result.skipped == 1
    assert result.failed == 1
    assert result.warnings == ["失败 1"]
    assert ticks == [(1, 3), (2, 3), (3, 3)]
