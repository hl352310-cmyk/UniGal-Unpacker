"""UniGal-Unpacker：跨引擎视觉小说解包编排器。"""

from __future__ import annotations

from .core import (
    ArchiveEntry,
    Capability,
    EngineAdapter,
    EngineRegistry,
    Orchestrator,
    ResourceItem,
    ResourceKind,
    UnknownEngineError,
    UnpackerError,
    UnpackResult,
)
from .engines import (
    BurikoAdapter,
    G00Adapter,
    KeyPakAdapter,
    KifAdapter,
    KirikiriAdapter,
    LacAdapter,
    OvkAdapter,
    OwpAdapter,
    PacSignedAdapter,
    PakAdapter,
    RealLiveAdapter,
    RenPyAdapter,
    YuRisAdapter,
)

__version__ = "1.5.1"

__all__ = [
    "ArchiveEntry",
    "Capability",
    "EngineAdapter",
    "EngineRegistry",
    "BurikoAdapter",
    "G00Adapter",
    "KeyPakAdapter",
    "KifAdapter",
    "OvkAdapter",
    "OwpAdapter",
    "LacAdapter",
    "KirikiriAdapter",
    "Orchestrator",
    "PakAdapter",
    "PacSignedAdapter",
    "RealLiveAdapter",
    "RenPyAdapter",
    "ResourceItem",
    "ResourceKind",
    "UnpackResult",
    "UnpackerError",
    "UnknownEngineError",
    "YuRisAdapter",
    "default_registry",
    "__version__",
]


def default_registry() -> EngineRegistry:
    """创建一个注册了所有内置引擎适配器的注册中心。"""
    registry = EngineRegistry()
    registry.register(BurikoAdapter())
    registry.register(G00Adapter())
    registry.register(KeyPakAdapter())
    registry.register(KifAdapter())
    registry.register(LacAdapter())
    registry.register(OvkAdapter())
    registry.register(OwpAdapter())
    registry.register(YuRisAdapter())
    registry.register(KirikiriAdapter())
    registry.register(RenPyAdapter())
    registry.register(RealLiveAdapter())
    registry.register(PakAdapter())
    registry.register(PacSignedAdapter())
    return registry
