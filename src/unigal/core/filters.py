"""归档内文件的选择性过滤。

用途
----
真实游戏封包动辄几个 GB，其中大量是语音（``.ogg``）和脚本，
而我们往往只想要 CG 或立绘。``--only`` / ``--exclude`` 让解包只挑需要的文件。

匹配规则
--------
- 使用 :mod:`fnmatch` 的通配符（``*`` ``?`` ``[seq]``）
- **不区分大小写**，但匹配的是完整相对路径，所以 ``*.png`` 也能匹配
  ``cg/ev/a.png``（``fnmatch`` 的 ``*`` 会跨目录匹配，符合直觉）
- 也支持直接写子串，如 ``ev`` 会命中 ``cg/ev/a.png``
"""

from __future__ import annotations

from fnmatch import fnmatchcase
from typing import Iterable

__all__ = ["matches", "FilterSpec"]


def _match_one(name_lower: str, pattern: str) -> bool:
    """单个模式是否命中。"""
    pat = pattern.strip().lower()
    if not pat:
        return False
    # 先按通配符匹配；不含通配符时退化为子串匹配，方便随手写关键词
    if any(ch in pat for ch in "*?["):
        return fnmatchcase(name_lower, pat.lstrip("/"))
    return pat in name_lower


class FilterSpec:
    """一个「包含/排除」规则集合，可复用于多次判断。"""

    def __init__(
        self,
        include: Iterable[str] | None = None,
        exclude: Iterable[str] | None = None,
    ) -> None:
        self.include = [p for p in (include or ()) if p.strip()]
        self.exclude = [p for p in (exclude or ()) if p.strip()]

    @property
    def active(self) -> bool:
        """是否设置了任何规则。"""
        return bool(self.include or self.exclude)

    def __call__(self, name: str) -> bool:
        return self.keep(name)

    def keep(self, name: str) -> bool:
        """``name`` 是否应当被解包。"""
        lowered = name.replace("\\", "/").lower()
        if self.exclude and any(_match_one(lowered, p) for p in self.exclude):
            return False
        if self.include:
            return any(_match_one(lowered, p) for p in self.include)
        return True

    def __repr__(self) -> str:  # pragma: no cover
        return f"<FilterSpec include={self.include} exclude={self.exclude}>"


def matches(
    name: str,
    include: Iterable[str] | None = None,
    exclude: Iterable[str] | None = None,
) -> bool:
    """一次性判断 ``name`` 是否命中规则。"""
    return FilterSpec(include, exclude).keep(name)
