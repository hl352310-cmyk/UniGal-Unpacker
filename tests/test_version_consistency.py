"""版本一致性测试：pyproject / ``unigal.__version__`` / 文档必须同源。

不依赖 ``tomllib``（CI 仍跑 Python 3.9），用正则从文本里取版本号。
"""

from __future__ import annotations

import re
from pathlib import Path

import unigal

ROOT = Path(__file__).resolve().parents[1]


def _pyproject_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    section = re.search(
        r"^\[project\]\s*$(.*?)(?=^\[)", text + "\n[", re.M | re.S
    )
    assert section is not None, "pyproject.toml 缺少 [project] 段"
    match = re.search(
        r'^version\s*=\s*"([^"]+)"', section.group(1), re.M
    )
    assert match is not None, "pyproject.toml [project] 缺少 version"
    return match.group(1)


def _stability_version() -> str:
    text = (ROOT / "docs" / "API-STABILITY.md").read_text(encoding="utf-8")
    match = re.search(r"当前版本\s*\*\*(\d+\.\d+\.\d+)\*\*", text)
    assert match is not None, "API-STABILITY.md 缺少「当前版本 **X.Y.Z**」"
    return match.group(1)


def test_versions_agree():
    assert _pyproject_version() == unigal.__version__
    assert _stability_version() == unigal.__version__


def test_version_format():
    assert re.fullmatch(r"\d+\.\d+\.\d+", unigal.__version__)
