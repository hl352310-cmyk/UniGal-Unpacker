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
    group_threshold: int = 300,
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

        # 单文件资源先解到 staging，全部完成后统一按前缀分组移动。
        # staging 用独立隐藏目录，避免与多文件包目录冲突。
        staging = output_dir / "_staging"
        single_results: list[UnpackResult] = []
        single_kinds: dict[int, str] = {}  # id(result) -> kind.value

        for i, arc in enumerate(archives, 1):
            single = arc.suffix.lower() in SINGLE_FILE_EXTS
            if single:
                pkg = staging
            else:
                pkg = output_dir / _unique_name(arc.stem, output_dir)
            pkg.mkdir(parents=True, exist_ok=True)

            # 把包内进度映射到全局，避免解大包时进度条长时间不动
            # （实测 474MB 的 fgimage.xp3 会让进度看起来卡在 50%）
            def _sub_progress(done, total_in, _idx=i, _name=arc.name):
                if progress is None:
                    return
                frac = done / total_in if total_in else 1.0
                progress(int((_idx - 1 + frac) * 1000), total * 1000, _name)

            try:
                result = orch.unpack(
                    arc, pkg, classify=True, key=key, engine=engine,
                    include=include, exclude=exclude,
                    progress=_sub_progress,
                )
                if single:
                    single_results.append(result)
                    if result.items:
                        single_kinds[id(result)] = result.items[0].kind.value
                elif organize_by_kind:
                    _organize_result(result, pkg)
                rep.results.append(result)
            except Exception as e:
                rep.errors.append(f"{arc.name}: {type(e).__name__}: {e}")
            if progress:
                # 兜底：某些引擎不回调 progress（如空包），确保封包边界推进
                progress(i * 1000, total * 1000, arc.name)

        # 统一分组单文件资源
        if single_results:
            _organize_single_files(
                single_results, single_kinds, staging, output_dir,
                organize_by_kind, group_threshold, rep,
            )

    if report:
        (output_dir / "unigal-scan-report.json").write_text(
            json.dumps(rep.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return rep


def _organize_single_files(
    results: list[UnpackResult],
    kinds: dict[int, str],
    staging: Path,
    output_dir: Path,
    organize_by_kind: bool,
    threshold: int,
    rep: ScanUnpackReport,
) -> None:
    """把 staging 里的单文件资源按 ``<kind>/<前缀组>/`` 移动。

    重名文件由 PathAllocator 在 staging 内已加后缀，这里保持其名字。
    """
    from collections import defaultdict

    from .organize import plan_groups

    by_kind: dict[str, list[tuple[UnpackResult, object]]] = defaultdict(list)
    for result in results:
        kind = kinds.get(id(result), "other")
        for item in result.items:
            by_kind[kind].append((result, item))

    for kind, pairs in by_kind.items():
        if organize_by_kind:
            plan = plan_groups([item.path.name for _, item in pairs], threshold=threshold)
            # 名字 → 目标组（同名时用列表索引区分）
            name_to_items: dict[str, list[object]] = defaultdict(list)
            for _, item in pairs:
                name_to_items[item.path.name].append(item)
        else:
            plan = {"_all": [item.path.name for _, item in pairs]}
            name_to_items = {item.path.name: [item] for _, item in pairs}

        for group, names in plan.items():
            target_dir = output_dir / (kind if organize_by_kind else "_all") / group
            target_dir.mkdir(parents=True, exist_ok=True)
            used: dict[Path, int] = {}
            for name in names:
                item = name_to_items[name].pop(0) if name_to_items[name] else None
                if item is None:
                    continue
                src = item.path
                if not src.is_file():
                    continue
                target = _unique(target_dir / name, used)
                try:
                    shutil.move(str(src), str(target))
                    item.path = target
                except OSError as e:
                    rep.errors.append(f"分类移动失败 {name}: {e}")

    # 清理空的 staging
    try:
        staging.rmdir()
    except OSError:
        pass


def _unique_name(stem: str, output_dir: Path) -> str:
    """输出目录内同名封包加 ``_1`` 后缀。"""
    base = stem
    n = 0
    while (output_dir / (base if n == 0 else f"{base}_{n}")).exists():
        n += 1
    return base if n == 0 else f"{base}_{n}"
