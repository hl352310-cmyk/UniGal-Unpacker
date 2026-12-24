"""Ren'Py 引擎适配器。

支持 ``.rpa`` 封包（RPA-2.0 / RPA-3.0 / RPA-3.2）。
索引是 pickle，解析时走白名单 Unpickler（见 :mod:`.rpa`），
避免恶意封包在解包过程中执行代码。
"""

from __future__ import annotations

from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import ArchiveEntry, Capability, UnpackResult
from unigal.core.reader import open_archive
from unigal.core.sink import OutputSink

from . import classify as _classify
from . import rpa as _rpa


class RenPyAdapter(EngineAdapter):
    """Ren'Py 引擎适配器。"""

    engine_id = "renpy"
    display_name = "Ren'Py"
    extensions = (".rpa",)
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        """通过头部 ``RPA-`` 标记判断（不只看扩展名）。"""
        if path.suffix.lower() != ".rpa":
            return False
        try:
            with open(path, "rb") as f:
                return _rpa.is_rpa(f.read(_rpa.HEADER_SCAN_LIMIT))
        except OSError:
            return False

    # -- 内部 ---------------------------------------------------------

    def _read_entries(self, data, result: UnpackResult):
        """解析头部与索引，返回 ``(header, entries)``。

        失败时返回 ``(None, [])``，原因写入 ``result.warnings``。
        """
        try:
            header = _rpa.read_header(data)
            entries = _rpa.parse_index(data, header)
        except ValueError as e:
            if result is not None:
                result.warnings.append(f"RPA 索引解析失败: {e}")
            return None, []

        total = len(data)
        for entry in entries:
            if entry.offset < 0 or entry.length < 0 or entry.offset + entry.length > total:
                if result is not None:
                    result.warnings.append(
                        f"条目越界，可能是不兼容的 RPA 变体: {entry.name}"
                        f"（offset={entry.offset}, length={entry.length}）"
                    )
                return header, []

        return header, entries

    # -- 接口实现 -----------------------------------------------------

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        """只解析索引，列出文件，不解包。"""
        probe = UnpackResult(archive_path=archive_path, engine_name=self.display_name)
        with open_archive(archive_path) as data:
            header, entries = self._read_entries(data, probe)

        if not entries:
            raise ValueError("；".join(probe.warnings) or "RPA 索引为空")

        return [
            ArchiveEntry(
                name=e.name,
                size=e.length,
                uncompressed_size=e.length,
                compressed=False,
                metadata={
                    "offset": e.offset,
                    "rpa_version": header.version,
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
        debug_layers: bool = False,
        debug_boxes: bool = False,
    ) -> UnpackResult:
        result = UnpackResult(archive_path=archive_path, engine_name=self.display_name)

        with open_archive(archive_path) as data:
            _header, entries = self._read_entries(data, result)
            if not entries:
                return result
            self._extract_all(
                data, entries, output_dir, result, classify, progress, filters
            )

        return result

    def _extract_all(
        self,
        data,
        entries,
        output_dir: Path,
        result: UnpackResult,
        classify: bool,
        progress,
        filters,
    ) -> None:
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
        )

        for i, entry in enumerate(entries):
            if not sink.keep(entry.name):
                sink.skip(i)
                continue

            try:
                content = _rpa.extract_entry(data, entry)
            except ValueError as e:
                # 与历史行为一致：单条目提取失败只记 warning，不计 failed，
                # 也不推进进度。
                result.warnings.append(f"提取失败 {entry.name}: {e}")
                continue

            sink.write(
                i,
                entry.name,
                content,
                size=entry.length,
                uncompressed_size=entry.length,
                compressed=False,
            )
