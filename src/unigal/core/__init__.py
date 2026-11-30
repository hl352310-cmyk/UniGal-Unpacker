"""UniGal-Unpacker 核心包。"""

from .engine import EngineAdapter
from .models import Capability, ResourceItem, ResourceKind, UnpackResult
from .registry import EngineRegistry
from .orchestrator import Orchestrator, UnpackerError, UnknownEngineError

__all__ = [
    "Capability",
    "EngineAdapter",
    "EngineRegistry",
    "Orchestrator",
    "ResourceItem",
    "ResourceKind",
    "UnpackResult",
    "UnpackerError",
    "UnknownEngineError",
]
