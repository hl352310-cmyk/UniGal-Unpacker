"""PAC 引擎适配器（次元错位恋人 / Totsugeki Love Heart）。

支持 ``.pac`` 归档，通过 ``PAC\\0`` magic 识别。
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

from . import pac as _pac


def _classify(name: str) -> ResourceKind:
    low = name.lower()
    if low.endswith((".ogg", ".wav", ".mp3")):
        return ResourceKind.AUDIO
    if low.endswith((".pgd", ".png", ".jpg", ".jpeg")):
        return ResourceKind.EVENT_CG
    if low.endswith((".csv", ".txt", ".xml")):
        return ResourceKind.SCRIPT
    return ResourceKind.OTHER


class PacSignedAdapter(EngineAdapter):
    engine_id = "pac_signed"  # 与现有 keypak/lac 的 .pak 区分
    display_name = "PAC Archive"
    extensions = (".pac",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        if path.suffix.lower() != ".pac":
            return False
        try:
            with open_archive(path) as data:
                head = bytes(data[:16])
                if len(head) < 16 or head[:4] != _pac.MAGIC:
                    return False
                n = int.from_bytes(head[8:12], "little")
                # 只验 magic + 合理的条目数，避免读全文件
                return 0 < n < 1_000_000
        except OSError:
            return False

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open_archive(archive_path) as data:
            arc = _pac.parse_pac(data)
            return [
                ArchiveEntry(
                    name=e.name,
                    size=e.size,
                    uncompressed_size=e.size,
                    compressed=False,
                    metadata={"offset": e.offset},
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
            arc = _pac.parse_pac(data)
            alloc = PathAllocator(output_dir)
            total = len(arc.entries)
            for i, entry in enumerate(arc.entries, 1):
                if filters is not None and not filters.keep(entry.name):
                    result.skipped += 1
                    continue
                try:
                    raw = _pac.extract_entry(data, entry)
                    out = alloc.allocate(entry.name)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(raw)
                    result.items.append(ResourceItem(
                        original_name=entry.name,
                        path=out,
                        kind=_classify(entry.name) if classify else ResourceKind.OTHER,
                        size=len(raw),
                        uncompressed_size=entry.size,
                        metadata={"offset": entry.offset},
                    ))
                except Exception as e:
                    result.failed += 1
                    result.warnings.append(f"提取失败 {entry.name}: {e}")
                if progress is not None:
                    progress(i, total)
        return result
