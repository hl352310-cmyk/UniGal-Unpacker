"""RealLive / NScripter 引擎适配器。

支持 ``.nsa`` 归档（clannad 的 ``arc.nsa`` / ``arc1.nsa`` 实测）。
"""

from __future__ import annotations

from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import (
    ArchiveEntry,
    Capability,
    UnpackResult,
)
from unigal.core.reader import open_archive
from unigal.core.sink import OutputSink

from . import classify as _classify
from . import nsa as _nsa


class RealLiveAdapter(EngineAdapter):
    """RealLive / NScripter 引擎适配器。"""

    engine_id = "reallive"
    display_name = "RealLive"
    extensions = (".nsa",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        """NSA 没有 magic，用扩展名 + 结构探测。"""
        if path.suffix.lower() != ".nsa":
            return False
        try:
            with open_archive(path) as data:
                if len(data) < 8:
                    return False
                # NSA 无 magic，必须解析完整索引确认（名字表可能很大）
                _nsa.parse_nsa(data)
                return True
        except Exception:
            return False

    # -- 内部 ---------------------------------------------------------

    @staticmethod
    def _parse(data, result: UnpackResult) -> _nsa.NsaArchive | None:
        try:
            return _nsa.parse_nsa(data)
        except _nsa.NsaError as e:
            result.warnings.append(f"NSA 索引解析失败: {e}")
            return None

    # -- 接口实现 -----------------------------------------------------

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open_archive(archive_path) as data:
            arc = self._parse(data, UnpackResult(
                archive_path=archive_path, engine_name=self.display_name
            ))
            if arc is None:
                raise ValueError("NSA 索引解析失败")
            return [
                ArchiveEntry(
                    name=e.name,
                    size=e.size,
                    uncompressed_size=e.original_size,
                    compressed=e.compressed,
                    metadata={
                        "offset": _nsa.entry_offset(arc, e),
                        "compression": e.compression,
                    },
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

            # 迭代变量从 1 开始，进度回调直接传 i；被过滤条目不推进进度
            sink = OutputSink(
                output_dir,
                result,
                classify=classify,
                filters=filters,
                progress=progress,
                total=len(arc.entries),
                classifier=_classify.classify,
                progress_base=0,          # progress(i, total)
                progress_on_skip=False,   # 被过滤条目不推进进度
                progress_on_error=True,   # 提取失败也推进进度
            )
            for i, entry in enumerate(arc.entries, 1):
                if not sink.keep(entry.name):
                    sink.skip(i)
                    continue

                try:
                    raw = _nsa.extract_entry(data, arc, entry)
                    sink.write(
                        i,
                        entry.name,
                        raw,
                        size=len(raw),
                        uncompressed_size=entry.original_size,
                        compressed=entry.compressed,
                        metadata={"offset": _nsa.entry_offset(arc, entry)},
                    )
                except Exception as e:
                    sink.fail(i, f"提取失败 {entry.name}: {e}")

        return result
