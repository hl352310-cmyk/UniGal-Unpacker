"""输出文件的自适应前缀分组。

为什么需要
----------
整游戏批量解包时，单文件资源（g00/g01/owp）可能上万张图。
全部平铺在一个目录无法浏览。本模块按文件名前缀自动分组，
让每个目录的文件数维持在可浏览规模。

算法
----
1. 基础深度 3 段（按 ``_`` 分割）：``__sys_bk_bg00`` → ``__sys``
2. 组内文件数 > threshold 时递归加深一段：``__sys`` → ``__sys_extra``
3. 若加深后会产生大量单文件组（平均 < min_group_size），
   放弃前缀细分，改用序号分桶（``part01/part02/...``）
4. 最多到 max_depth；段数不足时用完整文件名

所有决策都是**局部的**：每个组独立判断是否继续切分，
避免全局统一深度导致某些组碎片化。
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Iterable, TypeVar

T = TypeVar("T")

DEFAULT_THRESHOLD = 300
DEFAULT_MIN_GROUP_SIZE = 8
BASE_DEPTH = 3
MAX_DEPTH = 6


def prefix_key(name: str, depth: int) -> str:
    """取文件名前 ``depth`` 段作为组名。

    ``__sys_bk_bg00`` 按 ``_`` 切是 ``['', '', 'sys', 'bk', 'bg00']``，
    取 3 段拼回 ``__sys``，符合直觉。
    """
    stem = Path(name).stem
    if not stem:
        return "_misc"
    parts = stem.split("_")
    # 前导空段（如 __sys 的 ['', '', 'sys', ...]）保留为可读前缀，
    # 但全空时退回 _misc
    while len(parts) > 1 and parts[0] == "" and len(parts) - 1 > depth:
        parts.pop(0)
    if len(parts) <= depth:
        return stem
    key = "_".join(parts[:depth]).strip("_")
    return key or "_misc"


def plan_groups(
    names: Iterable[str],
    *,
    threshold: int = DEFAULT_THRESHOLD,
    min_group_size: int = DEFAULT_MIN_GROUP_SIZE,
    base_depth: int = BASE_DEPTH,
    max_depth: int = MAX_DEPTH,
) -> dict[str, list[str]]:
    """规划分组，返回 ``{组相对路径: [文件名, ...]}``。

    组路径用 ``/`` 分隔，可直接拼在输出目录下。
    """
    # 不去重：不同来源可能有同名文件，必须一一保留
    items = sorted(names)
    if not items:
        return {}
    result: dict[str, list[str]] = {}

    def split(group: list[str], depth: int, prefix: str) -> None:
        buckets: dict[str, list[str]] = defaultdict(list)
        for name in group:
            key = prefix_key(name, depth)
            buckets[key].append(name)

        # 单组（只有一个桶）且名字都一样时无需再切
        if len(buckets) == 1 and depth >= base_depth:
            result[_join(prefix, next(iter(buckets)))] = group
            return

        for key, members in buckets.items():
            path = _join(prefix, key)
            if len(members) <= threshold:
                result[path] = members
                continue
            if depth >= max_depth:
                # 按序号分桶兜底
                result.update(_bucket_by_index(members, path, threshold))
                continue

            # 试算更深一层：若碎片化（组数 > 文件数/min_group_size）则不采用
            deeper = defaultdict(list)
            for name in members:
                deeper[prefix_key(name, depth + 1)].append(name)
            avg = len(members) / max(len(deeper), 1)
            if len(deeper) > 1 and avg >= min_group_size:
                split(members, depth + 1, prefix)
            else:
                result.update(_bucket_by_index(members, path, threshold))

    # 先按基础深度试算：若碎片化（平均组大小 < min_group_size），
    # 逐步降低深度，直到组大小合理（最少 1 段）
    effective_base = base_depth
    while effective_base > 1:
        probe = defaultdict(list)
        for name in items:
            probe[prefix_key(name, effective_base)].append(name)
        if len(items) / max(len(probe), 1) >= min_group_size:
            break
        effective_base -= 1

    split(items, effective_base, "")
    return _merge_singletons(result, threshold)


def _merge_singletons(
    groups: dict[str, list[str]], threshold: int
) -> dict[str, list[str]]:
    """把零散文件合并到 ``_misc``（再按序号分桶），避免大量单文件目录。"""
    misc: list[str] = []
    for path in [p for p in groups if len(groups[p]) == 1]:
        misc += groups.pop(path)
    if misc:
        groups.update(_bucket_by_index(sorted(misc), "_misc", threshold))
    return groups


def _join(prefix: str, key: str) -> str:
    return f"{prefix}/{key}" if prefix else key


def _bucket_by_index(names: list[str], path: str, threshold: int) -> dict[str, list[str]]:
    """按序号切块：``path/part01``、``path/part02`` …"""
    out: dict[str, list[str]] = {}
    for i, start in enumerate(range(0, len(names), threshold), 1):
        out[_join(path, f"part{i:02d}")] = names[start:start + threshold]
    return out
