"""真实样本根目录解析（让测试与清单不绑定作者本机路径）。

样本都在作者本机的 ``D:/GAL*`` 下，仓库与 CI 不携带任何游戏素材。
为了让测试与清单既能本地跑、又能在任意机器/CI 上安全 skip：

- 每个「样本槽位」由环境变量指定，例如 ``UNIGAL_SAMPLE_ROOT``、
  ``UNIGAL_SAMPLE_ROOT_1``、``UNIGAL_SAMPLE_ROOT_2``、
  ``UNIGAL_SAMPLE_ROOT_PAK``、``UNIGAL_SAMPLE_ROOT_PIMG``；
- 不设环境变量时回退到历史默认路径（作者本机布局）；
- 返回的路径可能不存在，调用方照旧用 ``exists()`` 判断是否 skip。

清单文件里的 ``root_hint`` / ``source_hint`` 只写占位符
（如 ``"$UNIGAL_SAMPLE_ROOT_1"``），由 :func:`resolve_hint` 在运行时解析，
仓库里因此不出现本机绝对路径。
"""

from __future__ import annotations

import os
from pathlib import Path

#: 环境变量名 → 历史默认路径（仅作为未设环境变量时的回退）
_LEGACY_ROOTS: dict[str, str] = {
    "UNIGAL_SAMPLE_ROOT": "D:/GAL",
    "UNIGAL_SAMPLE_ROOT_1": "D:/GAL_1",
    "UNIGAL_SAMPLE_ROOT_2": "D:/GAL_2",
    "UNIGAL_SAMPLE_ROOT_PAK": "D:/GAL/白色相簿2",
    "UNIGAL_SAMPLE_ROOT_PIMG": "D:/GAL/(無修正ゲーム) 千恋万花 中国語版/unencrypted",
    # 单文件样本槽位（历史上散落在 test_psb.py / test_cz4.py 的 os.environ.get）
    "UNIGAL_SAMPLE_PIMG": r"D:\UniGal-samples\pimg\ev204_a.pimg",
    "UNIGAL_SAMPLE_PIMG_LAYERED": (
        r"D:\GAL\(無修正ゲーム) 千恋万花 中国語版\unencrypted\ev113_mm.pimg"
    ),
    "UNIGAL_SAMPLE_CZ4": "D:/test2/EF_011010.cz4",
    # 公开 CC0 样本集 FreeMote.Samples 的本地检出（PSB v1–v4 全量测试用，可选）
    "UNIGAL_PSB_SAMPLES": "D:/UniGal-samples/FreeMote.Samples",
}

#: 默认槽位对应的环境变量名
BASE_ENV = "UNIGAL_SAMPLE_ROOT"


def resolve_env(env_name: str) -> Path:
    """按环境变量名解析样本根：环境变量优先，未设则回退历史默认路径。"""
    value = os.environ.get(env_name)
    if value:
        return Path(value)
    if env_name not in _LEGACY_ROOTS:
        raise KeyError(f"未知样本环境变量: {env_name}")
    return Path(_LEGACY_ROOTS[env_name])


def sample_root(slot: str = "") -> Path:
    """返回指定槽位的样本根目录。

    ``slot`` 是环境变量名后缀：``""`` → ``UNIGAL_SAMPLE_ROOT``；
    ``"_1"`` / ``"_2"`` / ``"_PAK"`` / ``"_PIMG"`` 依次类推。
    """
    env_name = BASE_ENV + slot
    if env_name not in _LEGACY_ROOTS:
        raise KeyError(
            f"未知样本槽位: {slot!r}（已知: {sorted(_LEGACY_ROOTS)}）"
        )
    return resolve_env(env_name)


def resolve_hint(hint: str) -> Path:
    """解析清单里的 ``root_hint`` / ``source_hint``。

    以 ``$`` 开头表示环境变量占位符（如 ``"$UNIGAL_SAMPLE_ROOT"``），
    否则按普通路径处理（兼容旧格式清单）。
    """
    if hint.startswith("$"):
        return resolve_env(hint[1:])
    return Path(hint)
