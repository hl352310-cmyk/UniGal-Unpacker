"""白色相簿2 LAC\\0 音频归档引擎适配器。"""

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

from . import lac as _lac


class LacAdapter(EngineAdapter):
    """白色相簿2 LAC\\0 归档适配器。"""

    engine_id = "lac"
    display_name = "LAC0 Audio PAK"
    extensions = (".pak",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        if path.suffix.lower() != ".pak":
            return False
        try:
            with open_archive(path) as data:
                return bytes(data[:4]) == _lac.MAGIC
        except (OSError, ValueError):
            return False

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open_archive(archive_path) as data:
            try:
                arc = _lac.parse_lac(data)
            except _lac.LacError as e:
                raise ValueError(f"LAC 索引解析失败: {e}") from e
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
                arc = _lac.parse_lac(data)
            except _lac.LacError as e:
                result.warnings.append(f"LAC 索引解析失败: {e}")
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
                    content = _lac.extract(data, entry)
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
