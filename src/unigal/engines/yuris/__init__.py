"""YU-RIS 引擎适配器。

实现 ``EngineAdapter`` 接口，支持解包 YU-RIS 引擎的 .ypf 封包。
"""

from __future__ import annotations

from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import ArchiveEntry, ResourceItem, UnpackResult
from unigal.core.paths import PathAllocator

from . import classify as _classify
from . import ypf as _ypf


class YuRisAdapter(EngineAdapter):
    """YU-RIS 引擎适配器。"""

    engine_id = "yu-ris"
    display_name = "YU-RIS"
    extensions = (".ypf",)

    def can_handle(self, path: Path) -> bool:
        """通过文件头 magic 判断是否为 YPF 封包。"""
        if path.suffix.lower() != ".ypf":
            return False
        try:
            with open(path, "rb") as f:
                return f.read(4) == _ypf.MAGIC
        except OSError:
            return False

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        """只解析 YPF 索引，列出文件，不解包。"""
        data = archive_path.read_bytes()
        entries, _index_end = _ypf.parse_ypf(data)
        return [
            ArchiveEntry(
                name=e.decoded_name.replace("\\", "/"),
                size=e.comp_len,
                uncompressed_size=e.orig_len,
                compressed=bool(e.compressed),
                metadata={
                    "filetype": e.filetype,
                    "extension": e.extension,
                    "offset": e.offset,
                    "crc": e.crc,
                },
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
    ) -> UnpackResult:
        result = UnpackResult(archive_path=archive_path, engine_name=self.display_name)

        data = archive_path.read_bytes()
        entries, _index_end = _ypf.parse_ypf(data)

        total = len(entries)
        alloc = PathAllocator(output_dir)
        for i, entry in enumerate(entries):
            # 归档内原名（统一分隔符，仅用于展示与分类）
            rel_name = entry.decoded_name.replace("\\", "/")

            if filters is not None and not filters.keep(rel_name):
                result.skipped += 1
                if progress:
                    progress(i + 1, total)
                continue

            content, was_compressed = _ypf.extract_entry(data, entry)
            ext = entry.extension

            # 落盘路径经过安全清洗，保证不会逃逸出 output_dir
            out_path = alloc.allocate(rel_name)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(content)

            item = ResourceItem(
                original_name=rel_name,
                path=out_path,
                size=entry.comp_len,
                uncompressed_size=entry.orig_len,
                compressed=was_compressed,
                metadata={
                    "filetype": entry.filetype,
                    "extension": ext,
                },
            )
            if classify:
                item.kind = _classify.classify(rel_name)

            result.items.append(item)

            if progress:
                progress(i + 1, total)

        return result
