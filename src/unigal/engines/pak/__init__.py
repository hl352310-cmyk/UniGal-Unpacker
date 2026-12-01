"""KCAP PAK 引擎适配器（白色相簿2）。

支持 ``.pak`` 归档，通过 ``KCAP`` magic 识别。
"""

from __future__ import annotations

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

from . import classify as _classify
from . import pak as _pak


class PakAdapter(EngineAdapter):
    """KCAP PAK 引擎适配器。"""

    engine_id = "pak"
    display_name = "KCAP PAK"
    extensions = (".pak",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        """通过 KCAP magic 判断（不只看扩展名）。"""
        if path.suffix.lower() != ".pak":
            return False
        try:
            with open_archive(path) as data:
                return bytes(data[:4]) == _pak.MAGIC
        except OSError:
            return False

    @staticmethod
    def _parse(data, result: UnpackResult) -> _pak.PakArchive | None:
        try:
            return _pak.parse_pak(data)
        except _pak.PakError as e:
            result.warnings.append(f"KCAP 索引解析失败: {e}")
            return None

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open_archive(archive_path) as data:
            arc = self._parse(data, UnpackResult(
                archive_path=archive_path, engine_name=self.display_name
            ))
            if arc is None:
                raise ValueError("KCAP 索引解析失败")
            return [
                ArchiveEntry(
                    name=e.name,
                    size=e.packed_size,
                    uncompressed_size=e.original_size,
                    compressed=e.needs_decompress,
                    metadata={"offset": e.offset, "crc": hex(e.crc)},
                )
                for e in arc.entries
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
        result.output_dir = output_dir

        with open_archive(archive_path) as data:
            arc = self._parse(data, result)
            if arc is None:
                return result

            alloc = PathAllocator(output_dir)
            total = len(arc.entries)
            for i, entry in enumerate(arc.entries, 1):
                if filters is not None and not filters.keep(entry.name):
                    result.skipped += 1
                    continue

                try:
                    raw = _pak.extract_entry(data, entry)
                    out_path = alloc.allocate(entry.name)
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_bytes(raw)
                    result.items.append(ResourceItem(
                        original_name=entry.name,
                        path=out_path,
                        kind=_classify.classify(entry.name) if classify
                        else ResourceKind.OTHER,
                        size=len(raw),
                        uncompressed_size=entry.original_size,
                        compressed=entry.needs_decompress,
                        metadata={"offset": entry.offset, "crc": hex(entry.crc)},
                    ))
                except Exception as e:
                    result.failed += 1
                    result.warnings.append(f"提取失败 {entry.name}: {e}")

                if progress is not None:
                    progress(i, total)

        return result
