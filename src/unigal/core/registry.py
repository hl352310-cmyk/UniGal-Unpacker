"""插件注册中心：负责发现、注册和查询引擎适配器。

用法：
    registry = EngineRegistry()
    registry.register(YuRisAdapter())
    adapter = registry.detect(Path("game/data.ypf"))
"""

from __future__ import annotations

from pathlib import Path

from .engine import EngineAdapter


class EngineRegistry:
    """引擎适配器注册中心。"""

    def __init__(self) -> None:
        self._adapters: list[EngineAdapter] = []

    def register(self, adapter: EngineAdapter) -> None:
        """注册一个引擎适配器。"""
        if any(a.engine_id == adapter.engine_id for a in self._adapters):
            raise ValueError(f"引擎已注册: {adapter.engine_id}")
        self._adapters.append(adapter)

    def unregister(self, engine_id: str) -> None:
        """按 id 注销引擎适配器。"""
        self._adapters = [a for a in self._adapters if a.engine_id != engine_id]

    def get(self, engine_id: str) -> EngineAdapter | None:
        """按 id 获取引擎适配器。"""
        for a in self._adapters:
            if a.engine_id == engine_id:
                return a
        return None

    def detect(self, path: Path) -> EngineAdapter | None:
        """根据文件内容自动识别引擎。

        返回第一个 ``can_handle`` 为 True 的适配器；都不匹配则返回 None。
        """
        for adapter in self._adapters:
            if adapter.can_handle(path):
                return adapter
        return None

    def all(self) -> list[EngineAdapter]:
        """返回所有已注册的适配器（按注册顺序）。"""
        return list(self._adapters)

    def __len__(self) -> int:
        return len(self._adapters)
