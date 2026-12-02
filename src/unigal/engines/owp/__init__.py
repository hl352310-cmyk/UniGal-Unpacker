"""`.owp` 混淆音频引擎适配器（单文件 XOR 解码）。"""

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

from . import owp as _owp


class OwpAdapter(EngineAdapter):
    """将 XOR 混淆的 `.owp` 还原为标准 `.ogg`。"""

    engine_id = "owp"
    display_name = "OWP audio"
    extensions = (".owp",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    @staticmethod
    def _out_name(path: Path) -> str:
        return path.stem + ".ogg"

    def can_handle(self, path: Path) -> bool:
        if path.suffix.lower() != ".owp":
            return False
        try:
            with open_archive(path) as data:
                return _owp.is_owp(data)
        except (OSError, ValueError):
            return False

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open_archive(archive_path) as data:
            if not _owp.is_owp(data):
                raise ValueError("不是 OWP 文件")
            size = len(data)
        return [ArchiveEntry(
            name=self._out_name(archive_path),
            size=size,
            uncompressed_size=size,
            compressed=False,
        )]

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
            if not _owp.is_owp(data):
                result.warnings.append("不是 OWP 文件（XOR 后不是 OggS）")
                result.failed += 1
                return result
            name = self._out_name(archive_path)
            if filters is not None and not filters.keep(name):
                result.skipped += 1
                if progress:
                    progress(1, 1)
                return result
            try:
                content = _owp.decode(bytes(data))
                out = PathAllocator(output_dir).allocate(name)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(content)
                result.items.append(ResourceItem(
                    original_name=name,
                    path=out,
                    kind=ResourceKind.AUDIO if classify else ResourceKind.OTHER,
                    size=len(content),
                    uncompressed_size=len(content),
                    compressed=False,
                ))
            except Exception as e:
                result.warnings.append(f"解码失败: {type(e).__name__}: {e}")
                result.failed += 1
            if progress:
                progress(1, 1)
        return result
