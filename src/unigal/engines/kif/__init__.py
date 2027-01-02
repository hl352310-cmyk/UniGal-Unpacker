"""CatSystem2 KIF/INT 归档引擎适配器。"""

from __future__ import annotations

from pathlib import Path

from unigal.core.classify import classify_by_extension
from unigal.core.engine import EngineAdapter
from unigal.core.models import ArchiveEntry, Capability, UnpackResult
from unigal.core.reader import open_archive
from unigal.core.sink import OutputSink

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
                arc = _kif.parse_kif(data, verify=False)
            except _kif.KifError as e:
                result.warnings.append(f"KIF 索引解析失败: {e}")
                result.failed += 1
                return result

            sink = OutputSink(
                output_dir,
                result,
                classify=classify,
                classifier=classify_by_extension,
                filters=filters,
                progress=progress,
                total=len(arc.entries),
                progress_base=1,          # progress(i+1, total)
                progress_on_skip=True,    # 被过滤条目也推进进度
                progress_on_error=True,   # 单条目失败也推进进度
            )
            for i, entry in enumerate(arc.entries):
                name = entry.name.replace("\\", "/")
                if not name:
                    name = f"unnamed_{i}"
                if not sink.keep(name):
                    sink.skip(i)
                    continue
                try:
                    content = _kif.extract(data, entry, arc)
                    sink.write(
                        i,
                        name,
                        content,
                        size=entry.size,
                        uncompressed_size=len(content),
                        compressed=False,
                    )
                except Exception as e:
                    sink.fail(i, f"提取失败 {name}: {type(e).__name__}: {e}")
        return result
