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
from .reader import ArchiveData, open_archive
from .registry import EngineRegistry
from .sink import OutputSink

__all__ = [
    "REPORT_FILENAME",
    "ArchiveData",
    "ArchiveEntry",
    "Capability",
    "EngineAdapter",
    "EngineRegistry",
    "Orchestrator",
    "OutputSink",
    "PathAllocator",
    "ResourceItem",
    "ResourceKind",
    "UnpackResult",
    "UnpackerError",
    "UnknownEngineError",
    "open_archive",
    "safe_relative_path",
]
