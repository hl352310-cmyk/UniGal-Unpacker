"""RealLive / Siglus G00 单文件位图适配器。"""

from __future__ import annotations

from pathlib import Path

from unigal.core.engine import EngineAdapter
from unigal.core.models import ArchiveEntry, Capability, ResourceItem, ResourceKind, UnpackResult
from unigal.core.paths import PathAllocator

from . import g00 as _g00


class G00Adapter(EngineAdapter):
    """把 ``.g00`` / ``.g01`` 位图解码为 PNG。"""

    engine_id = "g00"
    display_name = "RealLive G00"
    extensions = (".g00", ".g01")
    capabilities = frozenset({Capability.SELECTIVE_EXTRACTION})

    def can_handle(self, path: Path) -> bool:
        if path.suffix.lower() not in self.extensions:
            return False
        try:
            with open(path, "rb") as f:
                head = f.read(65536)
            return _g00.is_g00(head, path.stat().st_size)
        except OSError:
            return False

    @staticmethod
    def _suffix(path: Path) -> str:
        """type3 解出 JPEG，其余解出 PNG。"""
        try:
            with open(path, "rb") as f:
                t = f.read(1)
            return ".jpeg" if t == b"\x03" else ".png"
        except OSError:
            return ".png"

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        with open(archive_path, "rb") as f:
            data = f.read(13)
        if len(data) < 13:
            raise ValueError("G00 文件太短")
        t = data[0]
        w, h = __import__("struct").unpack_from("<HH", data, 1)
        return [
            ArchiveEntry(
                name=archive_path.stem + self._suffix(archive_path),
                size=archive_path.stat().st_size,
                uncompressed_size=w * h * 4,
                compressed=True,
                metadata={"g00_type": t, "width": w, "height": h},
            )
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
        suffix = self._suffix(archive_path)
        name = archive_path.stem + suffix
        decoded_kind = "jpeg" if suffix == ".jpeg" else "png"
        if filters is not None and not filters.keep(name):
            result.skipped += 1
            if progress:
                progress(1, 1)
            return result
        try:
            png = _g00.decode_g00(archive_path.read_bytes())
        except Exception as exc:
            result.warnings.append(f"G00 解码失败: {type(exc).__name__}: {exc}")
            result.failed += 1
            return result
        out = PathAllocator(output_dir).allocate(name)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(png)
        item = ResourceItem(
            original_name=name,
            path=out,
            kind=ResourceKind.EVENT_CG if classify else ResourceKind.OTHER,
            size=archive_path.stat().st_size,
            uncompressed_size=len(png),
            compressed=True,
            metadata={"decoded": decoded_kind},
        )
        result.items.append(item)
        if progress:
            progress(1, 1)
        return result
