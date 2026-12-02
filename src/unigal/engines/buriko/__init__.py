"""BURIKO / Ethornell ARC20 引擎适配器。"""

from __future__ import annotations

from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import ArchiveEntry, Capability, ResourceItem, UnpackResult
from unigal.core.paths import PathAllocator
from unigal.core.reader import open_archive

from . import arc as _arc
from . import classify as _classify


class BurikoAdapter(EngineAdapter):
    """BURIKO ARC20 归档适配器。"""

    engine_id = "buriko"
    display_name = "BURIKO ARC20"
    extensions = (".arc",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        try:
            with open(path, "rb") as f:
                head = f.read(16)
        except OSError:
            return False
        return _arc.is_arc20(head)

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open_archive(archive_path) as data:
            entries = _arc.parse_arc(data)
        return [
            ArchiveEntry(
                name=e.name.replace("\\", "/"),
                size=e.size,
                uncompressed_size=e.size,
                compressed=False,
                metadata={"offset": e.offset},
            )
            for e in entries
        ]

    def unpack(
        self,
        archive_path: Path,
        output_dir: Path,
        *,
        classify: bool = True,
        progress=None,
        key=None,
        filters=None,
        debug_layers: bool = False,
        debug_boxes: bool = False,
    ) -> UnpackResult:
        result = UnpackResult(archive_path=archive_path, engine_name=self.display_name)
        with open_archive(archive_path) as data:
            try:
                entries = _arc.parse_arc(data)
            except ValueError as exc:
                result.warnings.append(f"ARC20 索引解析失败: {exc}")
                result.failed += 1
                return result
            total = len(entries)
            alloc = PathAllocator(output_dir)
            for i, e in enumerate(entries):
                rel = e.name.replace("\\", "/") or f"unnamed_{i}"
                if filters is not None and not filters.keep(rel):
                    result.skipped += 1
                    if progress:
                        progress(i + 1, total)
                    continue
                try:
                    content = _arc.extract_entry(data, e)
                except Exception as exc:
                    result.warnings.append(f"提取失败 {e.name}: {type(exc).__name__}: {exc}")
                    result.failed += 1
                    if progress:
                        progress(i + 1, total)
                    continue
                out_path = alloc.allocate(rel)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(content)
                item = ResourceItem(
                    original_name=rel,
                    path=out_path,
                    size=e.size,
                    uncompressed_size=len(content),
                    compressed=False,
                )
                if classify:
                    item.kind = _classify.classify(rel)
                result.items.append(item)
                if progress:
                    progress(i + 1, total)
        return result
