"""Key 社（VisualArts）PAK 引擎适配器。

Kanon / Harmonia Full HD Edition 使用，无 magic，靠索引结构识别。
"""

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

from . import cz4 as _cz4
from . import keypak as _keypak


class KeyPakAdapter(EngineAdapter):
    """Key PAK 归档适配器。"""

    engine_id = "keypak"
    display_name = "Key PAK"
    extensions = (".pak",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        if path.suffix.lower() != ".pak":
            return False
        try:
            with open_archive(path) as data:
                if bytes(data[:4]) == b"KCAP":  # 交给 pak 引擎
                    return False
                return _keypak.is_keypak(data)
        except (OSError, ValueError):
            return False

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open_archive(archive_path) as data:
            try:
                arc = _keypak.parse_keypak(data)
            except _keypak.KeyPakError as e:
                raise ValueError(f"Key PAK 索引解析失败: {e}") from e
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
                arc = _keypak.parse_keypak(data)
            except _keypak.KeyPakError as e:
                result.warnings.append(f"Key PAK 索引解析失败: {e}")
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
                    content = _keypak.extract(data, entry)
                    compressed = False
                    # Key PAK 内多为 CZ4 私有压缩图片，解码为 PNG 才能打开
                    if _cz4.is_cz(content):
                        try:
                            image = _cz4.decode_cz(content)
                            content = _cz4.to_png(image)
                            name = name + ".png"
                            compressed = True
                        except _cz4.CzError as e:
                            # 解码失败时保留原始数据，避免丢失内容
                            result.warnings.append(
                                f"CZ 图片解码失败 {name}: {e}（已保留原始数据）"
                            )
                    out = alloc.allocate(name)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(content)
                    result.items.append(
                        ResourceItem(
                            original_name=name,
                            path=out,
                            size=entry.size,
                            uncompressed_size=len(content),
                            compressed=compressed,
                        )
                    )
                except Exception as e:
                    result.warnings.append(f"提取失败 {name}: {type(e).__name__}: {e}")
                    result.failed += 1
                if progress:
                    progress(i + 1, total)
        return result
