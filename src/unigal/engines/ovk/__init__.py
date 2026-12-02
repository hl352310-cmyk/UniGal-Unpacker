"""RealLive OVK 语音归档引擎适配器。"""

from __future__ import annotations

import struct
from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import (
    ArchiveEntry,
    Capability,
    ResourceItem,
    ResourceKind,
    UnpackResult,
)
from unigal.core.paths import PathAllocator
from unigal.core.reader import open_archive

from . import ovk as _ovk


class OvkAdapter(EngineAdapter):
    """RealLive OVK 语音归档适配器。"""

    engine_id = "ovk"
    display_name = "RealLive OVK"
    extensions = (".ovk",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        if path.suffix.lower() != ".ovk":
            return False
        try:
            with open_archive(path) as data:
                _ovk.parse_ovk(data, path.stem)
                return True
        except (OSError, ValueError, struct.error):
            return False

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open_archive(archive_path) as data:
            try:
                arc = _ovk.parse_ovk(data, archive_path.stem)
            except _ovk.OvkError as e:
                raise ValueError(f"OVK 索引解析失败: {e}") from e
        return [
            ArchiveEntry(
                name=e.name,
                size=e.size,
                uncompressed_size=e.size,
                compressed=False,
                metadata={"sound_id": e.sound_id, "offset": e.offset},
            )
            for e in arc.entries
        ]

    def unpack(
        self,
        archive_path: Path,
        output_dir: Path,
        *,
        classify: bool = False,
        progress=None,
        key=None,
        filters=None,
        debug_layers: bool = False,
        debug_boxes: bool = False,
    ) -> UnpackResult:
        result = UnpackResult(archive_path=archive_path, engine_name=self.display_name)
        with open_archive(archive_path) as data:
            try:
                arc = _ovk.parse_ovk(data, archive_path.stem)
            except _ovk.OvkError as e:
                result.warnings.append(f"OVK 索引解析失败: {e}")
                result.failed += 1
                return result

            total = len(arc.entries)
            alloc = PathAllocator(output_dir)
            for i, entry in enumerate(arc.entries):
                if filters is not None and not filters.keep(entry.name):
                    result.skipped += 1
                    if progress:
                        progress(i + 1, total)
                    continue
                try:
                    content = _ovk.extract(data, entry)
                    out = alloc.allocate(entry.name)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(content)
                    result.items.append(
                        ResourceItem(
                            original_name=entry.name,
                            path=out,
                            kind=ResourceKind.AUDIO if classify else ResourceKind.OTHER,
                            size=entry.size,
                            uncompressed_size=len(content),
                            compressed=False,
                            metadata={"sound_id": entry.sound_id},
                        )
                    )
                except Exception as e:
                    result.warnings.append(f"提取失败 {entry.name}: {type(e).__name__}: {e}")
                    result.failed += 1
                if progress:
                    progress(i + 1, total)
        return result
