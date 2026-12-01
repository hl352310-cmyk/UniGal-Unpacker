"""UniGal-Unpacker 核心包。"""

from .engine import EngineAdapter
from .models import ArchiveEntry, Capability, ResourceItem, ResourceKind, UnpackResult
from .orchestrator import (
    REPORT_FILENAME,
    Orchestrator,
    UnpackerError,
    UnknownEngineError,
)
from .paths import PathAllocator, safe_relative_path
from .registry import EngineRegistry

__all__ = [
    "REPORT_FILENAME",
    "ArchiveEntry",
    "Capability",
    "EngineAdapter",
    "EngineRegistry",
    "Orchestrator",
    "PathAllocator",
    "ResourceItem",
    "ResourceKind",
    "UnpackResult",
    "UnpackerError",
    "UnknownEngineError",
    "safe_relative_path",
]
