"""CatSystem2 KIF/INT 归档引擎适配器。"""

from __future__ import annotations

from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import (
    ArchiveEntry,
    Capability,
    ResourceItem,
    UnpackResult,
)
from unigal.core.paths import PathAllocator
from unigal.core.reader import open_archive

from . import kif as _kif


class KifAdapter(EngineAdapter):
    """CatSystem2 `.int` 归档适配器（支持加密的 KIF）。"""

    engine_id = "kif"
    display_name = "CatSystem2 KIF"
    extensions = (".int",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        if path.suffix.lower() != ".int":
            return False
        try:
            with open_archive(path) as data:
                return bytes(data[:4]) == _kif.MAGIC
        except (OSError, ValueError):
            return False

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open_archive(archive_path) as data:
            try:
                arc = _kif.parse_kif(data, verify=False)
            except _kif.KifError as e:
                raise ValueError(f"KIF 索引解析失败: {e}") from e
        return [
            ArchiveEntry(
                name=e.name,
                size=e.size,
                uncompressed_size=e.size,
                compressed=False,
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
                arc = _kif.parse_kif(data, verify=False)
            except _kif.KifError as e:
                result.warnings.append(f"KIF 索引解析失败: {e}")
                result.failed += 1
                return result

            total = len(arc.entries)
            alloc = PathAllocator(output_dir)
            for i, entry in enumerate(arc.entries):
                name = entry.name.replace("\\", "/")
                if not name:
                    name = f"unnamed_{i}"
                if filters is not None and not filters.keep(name):
                    result.skipped += 1
                    if progress:
                        progress(i + 1, total)
                    continue
                try:
                    content = _kif.extract(data, entry, arc)
                    out = alloc.allocate(name)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(content)
                    result.items.append(
                        ResourceItem(
                            original_name=name,
                            path=out,
                            size=entry.size,
                            uncompressed_size=len(content),
                            compressed=False,
                        )
                    )
                except Exception as e:
                    result.warnings.append(f"提取失败 {name}: {type(e).__name__}: {e}")
                    result.failed += 1
                if progress:
                    progress(i + 1, total)
        return result
