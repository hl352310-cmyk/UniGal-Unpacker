"""YU-RIS 引擎适配器。

实现 ``EngineAdapter`` 接口，支持解包 YU-RIS 引擎的 .ypf 封包。
"""

from __future__ import annotations

from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import ResourceItem, UnpackResult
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

    def unpack(
        self,
        archive_path: Path,
        output_dir: Path,
        *,
        classify: bool = True,
        progress=None,
        key=None,
    ) -> UnpackResult:
        result = UnpackResult(archive_path=archive_path, engine_name=self.display_name)

        data = archive_path.read_bytes()
        entries, _index_end = _ypf.parse_ypf(data)

        total = len(entries)
        alloc = PathAllocator(output_dir)
        for i, entry in enumerate(entries):
            content, was_compressed = _ypf.extract_entry(data, entry)

            # 归档内原名（统一分隔符，仅用于展示与分类）
            rel_name = entry.decoded_name.replace("\\", "/")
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
