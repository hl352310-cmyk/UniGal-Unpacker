"""批量扫描解包编排：整个游戏目录 / 压缩包 → 每包独立解包并按类型整理。

输出结构（默认 organize_by_kind=True）::

    output_dir/
      <封包名>/
        event_cg/    background/   character/   audio/
        video/       script/       system_ui/   misc/   other/
      unigal-scan-report.json

``organize_by_kind=False``（CLI ``--flat`` / GUI 取消勾选）时，
每个封包目录下保留归档内的原始路径结构，不移动任何文件。
"""

from __future__ import annotations

import json
import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .container import ContainerError, extract_container, is_container
from .models import ResourceKind, UnpackResult
from .orchestrator import Orchestrator
from .registry import EngineRegistry
from .scanner import scan_archives

#: 单文件资源格式：每个文件解码出 1 个产物，无需为单个文件建独立包目录。
#: 批量时这些格式解到公共目录（images/ 或 audio/），显著减少目录数与 I/O。
SINGLE_FILE_EXTS = frozenset({".g00", ".g01", ".owp"})


@dataclass
class ScanUnpackReport:
    """整批扫描解包的汇总。"""

    source: Path
    output_dir: Path
    archives_found: int = 0
    results: list[UnpackResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    organized: bool = True

    @property
    def total_files(self) -> int:
        return sum(r.total for r in self.results)

    @property
    def total_failed(self) -> int:
        return sum(r.failed for r in self.results)

    def count_by_kind(self) -> Counter:
        counts: Counter = Counter()
        for r in self.results:
            for kind, n in r.count_by_kind().items():
                counts[kind.value] += n
        return counts

    def to_dict(self) -> dict:
        return {
            "source": str(self.source),
            "output_dir": str(self.output_dir),
            "archives_found": self.archives_found,
            "archives_unpacked": len(self.results),
            "total_files": self.total_files,
            "total_failed": self.total_failed,
            "organized": self.organized,
            "counts": dict(self.count_by_kind()),
            "errors": self.errors,
            "archives": [
                {
                    "archive": str(r.archive_path),
                    "engine": r.engine_name,
                    "total": r.total,
                    "failed": r.failed,
                    "counts": {k.value: v for k, v in r.count_by_kind().items()},
                }
                for r in self.results
            ],
        }


def _organize_result(result: UnpackResult, package_dir: Path) -> None:
    """把 result 解出的文件按 kind 移进 package_dir/<kind>/ 子目录。

    只移动 result.items 里记录的文件；同名冲突由 ``_unique`` 处理。
    """
    used: dict[Path, int] = {}
    for item in result.items:
        src = item.path
        if not src.is_file():
            continue
        kind_dir = package_dir / item.kind.value
        kind_dir.mkdir(parents=True, exist_ok=True)
        target = _unique(kind_dir / src.name, used)
        try:
            shutil.move(str(src), str(target))
            item.path = target
        except OSError:
            # 移动失败就留在原处，不让单个文件毁掉整批
            result.warnings.append(f"分类移动失败: {src.name}")


def _unique(path: Path, used: dict[Path, int]) -> Path:
    """给重名文件加 ``_1/_2`` 后缀。"""
    n = used.get(path, 0)
    used[path] = n + 1
    if n == 0:
        return path
    return path.with_name(f"{path.stem}_{n}{path.suffix}")


def scan_unpack(
    source: str | Path,
    output_dir: str | Path,
    registry: EngineRegistry,
    *,
    organize_by_kind: bool = True,
    recursive: bool = True,
    verify_magic: bool = True,
    progress=None,
    key=None,
    engine: str | None = None,
    include=None,
    exclude=None,
    report: bool = True,
    max_total_size: int = 10 * 1024 * 1024 * 1024,
) -> ScanUnpackReport:
    """扫描 source 下的封包并批量解包。

    Parameters
    ----------
    source:
        目录、单个封包，或 zip/rar/7z 压缩包。
    output_dir:
        输出根目录。每个封包解到 ``output_dir/<封包名>/``。
    organize_by_kind:
        True 时在每包目录内按 9 类分目录；False 保留原始结构。
    progress:
        ``progress(done, total, name)`` 回调。
    """
    source = Path(source)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    orch = Orchestrator(registry)
    rep = ScanUnpackReport(source=source, output_dir=output_dir, organized=organize_by_kind)

    with extract_container(source, max_total_size=max_total_size) as scan_root:
        if is_container(source):
            rep.errors.append(f"已从压缩包解压到临时目录: {source.name}")
        archives = scan_archives(
            scan_root,
            registry,
            recursive=recursive,
            verify_magic=verify_magic,
            exclude={output_dir},
        )
        rep.archives_found = len(archives)
        total = len(archives)

        for i, arc in enumerate(archives, 1):
            # 单文件资源（.g00/.g01/.owp 等）不建独立包目录，
            # 直接解到公共目录，避免上万张图产生上万个空壳目录。
            single = arc.suffix.lower() in SINGLE_FILE_EXTS
            if single:
                pkg = output_dir / "images" if arc.suffix.lower() in (".g00", ".g01") else output_dir / "audio"
                pkg.mkdir(parents=True, exist_ok=True)
            else:
                pkg = output_dir / _unique_name(arc.stem, output_dir)
            try:
                result = orch.unpack(
                    arc, pkg, classify=True, key=key, engine=engine,
                    include=include, exclude=exclude,
                )
                if organize_by_kind and not single:
                    _organize_result(result, pkg)
                # 单文件资源由 PathAllocator 保证唯一名，无需额外处理
                rep.results.append(result)
            except Exception as e:
                rep.errors.append(f"{arc.name}: {type(e).__name__}: {e}")
            if progress:
                progress(i, total, arc.name)

    if report:
        (output_dir / "unigal-scan-report.json").write_text(
            json.dumps(rep.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return rep


def _unique_name(stem: str, output_dir: Path) -> str:
    """输出目录内同名封包加 ``_1`` 后缀。"""
    base = stem
    n = 0
    while (output_dir / (base if n == 0 else f"{base}_{n}")).exists():
        n += 1
    return base if n == 0 else f"{base}_{n}"
