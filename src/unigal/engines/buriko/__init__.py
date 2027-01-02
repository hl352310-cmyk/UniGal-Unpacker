"""BURIKO / Ethornell ARC20 引擎适配器。"""

from __future__ import annotations

from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import ArchiveEntry, Capability, UnpackResult
from unigal.core.reader import open_archive
from unigal.core.sink import OutputSink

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
        result.output_dir = output_dir
        with open_archive(archive_path) as data:
            try:
                entries = _arc.parse_arc(data)
            except ValueError as exc:
                result.warnings.append(f"ARC20 索引解析失败: {exc}")
                result.failed += 1
                return result
            sink = OutputSink(
                output_dir,
                result,
                classify=classify,
                filters=filters,
                progress=progress,
                total=len(entries),
                classifier=_classify.classify,
                progress_base=1,          # progress(i+1, total)
                progress_on_skip=True,    # 被过滤条目也推进进度
                progress_on_error=True,   # 提取失败也推进进度
            )
            for i, e in enumerate(entries):
                rel = e.name.replace("\\", "/") or f"unnamed_{i}"
                if not sink.keep(rel):
                    sink.skip(i)
                    continue
                try:
                    content = _arc.extract_entry(data, e)
                except Exception as exc:
                    sink.fail(i, f"提取失败 {e.name}: {type(exc).__name__}: {exc}")
                    continue
                sink.write(
                    i,
                    rel,
                    content,
                    size=e.size,
                    uncompressed_size=len(content),
                    compressed=False,
                )
        return result
