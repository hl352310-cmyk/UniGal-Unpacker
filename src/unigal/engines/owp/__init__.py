"""`.owp` 混淆音频引擎适配器（单文件 XOR 解码）。"""

from __future__ import annotations

from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import (
    ArchiveEntry,
    Capability,
    ResourceKind,
    UnpackResult,
)
from unigal.core.reader import open_archive
from unigal.core.sink import OutputSink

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
        result.output_dir = output_dir
        with open_archive(archive_path) as data:
            if not _owp.is_owp(data):
                result.warnings.append("不是 OWP 文件（XOR 后不是 OggS）")
                result.failed += 1
                return result
            name = self._out_name(archive_path)
            # 单文件条目：i=0 + progress_base=1 → progress(1, 1)
            sink = OutputSink(
                output_dir,
                result,
                classify=classify,
                filters=filters,
                progress=progress,
                total=1,
                progress_base=1,
                progress_on_skip=True,    # 被过滤也推进进度
                progress_on_error=True,   # 解码失败也推进进度
            )
            if not sink.keep(name):
                sink.skip(0)
                return result
            try:
                content = _owp.decode(bytes(data))
                sink.write(
                    0,
                    name,
                    content,
                    size=len(content),
                    uncompressed_size=len(content),
                    compressed=False,
                    kind=ResourceKind.AUDIO if classify else ResourceKind.OTHER,
                )
            except Exception as e:
                sink.fail(0, f"解码失败: {type(e).__name__}: {e}")
        return result
