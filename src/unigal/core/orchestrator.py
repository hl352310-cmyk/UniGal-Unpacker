"""编排器：调度整个解包流程。

负责：
1. 自动识别引擎
2. 创建输出目录
3. 调用对应引擎适配器解包
4. 汇总结果
"""

from __future__ import annotations

import json
from pathlib import Path

from .filters import FilterSpec
from .models import UnpackResult
from .registry import EngineRegistry

#: 解包报告默认文件名（写入输出目录）
REPORT_FILENAME = "unigal-report.json"


class UnpackerError(Exception):
    """解包相关的通用异常。"""


class UnknownEngineError(UnpackerError):
    """无法识别归档文件所属引擎。"""


class Orchestrator:
    """解包编排器。"""

    def __init__(self, registry: EngineRegistry | None = None) -> None:
        self.registry = registry or EngineRegistry()

    def unpack(
        self,
        archive_path: str | Path,
        output_dir: str | Path | None = None,
        *,
        classify: bool = True,
        progress=None,
        key=None,
        report: bool = False,
        engine: str | None = None,
        include=None,
        exclude=None,
        debug_layers: bool = False,
        debug_boxes: bool = False,
    ) -> UnpackResult:
        """解包单个归档文件。

        参数
        ----
        archive_path:
            归档文件路径。
        output_dir:
            输出目录。默认在归档同目录下创建
            ``<归档名>_unpacked`` 目录。
        classify:
            是否进行资源分类。
        progress:
            进度回调 ``progress(done, total)``。
        key:
            可选的解密密钥，传递给声明了加密能力的引擎。
        report:
            是否在输出目录写入 ``unigal-report.json`` 解包报告。
        engine:
            强制使用指定引擎（engine_id），跳过自动识别。
            用于自动识别失败或同名扩展名冲突的场景。
        include / exclude:
            选择性解包的匹配模式（通配符或子串，不区分大小写）。
            见 :class:`unigal.core.filters.FilterSpec`。
        """
        archive_path = Path(archive_path)
        if not archive_path.is_file():
            raise UnpackerError(f"文件不存在: {archive_path}")

        adapter = self.resolve_adapter(archive_path, engine)
        if adapter is None:
            raise UnknownEngineError(
                f"无法识别归档文件的引擎: {archive_path.name}"
            )

        if output_dir is None:
            output_dir = archive_path.with_name(
                f"{archive_path.stem}_unpacked"
            )
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        spec = FilterSpec(include, exclude)
        result = adapter.unpack(
            archive_path,
            output_dir,
            classify=classify,
            progress=progress,
            key=key,
            filters=spec if spec.active else None,
            debug_layers=debug_layers,
            debug_boxes=debug_boxes,
        )
        result.archive_path = archive_path
        result.engine_name = adapter.display_name
        result.output_dir = output_dir

        if report:
            result.write_report(output_dir / REPORT_FILENAME)

        return result

    def resolve_adapter(self, path: Path, engine: str | None = None):
        """返回用于处理 ``path`` 的适配器。

        ``engine`` 非空时按 id 强制指定（不做 magic 校验），
        否则走自动识别。
        """
        if engine:
            adapter = self.registry.get(engine)
            if adapter is None:
                available = ", ".join(a.engine_id for a in self.registry.all())
                raise UnknownEngineError(
                    f"未注册的引擎: {engine}（可用: {available}）"
                )
            return adapter
        return self.registry.detect(path)

    def list_entries(
        self,
        archive_path: str | Path,
        *,
        engine: str | None = None,
        key=None,
        include=None,
        exclude=None,
    ) -> list:
        """只解析索引，列出归档内文件，不解包。

        返回 :class:`~unigal.core.models.ArchiveEntry` 列表；
        设置 ``include`` / ``exclude`` 时先按同样规则过滤。
        """
        archive_path = Path(archive_path)
        if not archive_path.is_file():
            raise UnpackerError(f"文件不存在: {archive_path}")

        adapter = self.resolve_adapter(archive_path, engine)
        if adapter is None:
            raise UnknownEngineError(
                f"无法识别归档文件的引擎: {archive_path.name}"
            )

        try:
            entries = adapter.list_entries(archive_path, key=key)
        except NotImplementedError as e:
            raise UnpackerError(str(e)) from e
        except ValueError as e:
            raise UnpackerError(f"无法解析归档索引: {e}") from e

        spec = FilterSpec(include, exclude)
        if spec.active:
            entries = [e for e in entries if spec.keep(e.name)]
        return entries

    def unpack_many(
        self,
        archive_paths: list[str | Path],
        output_base: str | Path | None = None,
        *,
        classify: bool = True,
        progress=None,
        key=None,
        report: bool = False,
        engine: str | None = None,
        include=None,
        exclude=None,
    ) -> list[UnpackResult]:
        """批量解包多个归档文件。

        每个归档解到 ``output_base/<归档名>/``。设置了 ``report`` 时，
        除了每个归档各自的报告外，还会在 ``output_base`` 下写一份
        汇总报告 ``unigal-report.json``。

        单个归档失败不会中断整批，失败信息记入该归档的
        :attr:`UnpackResult.warnings`。
        """
        results: list[UnpackResult] = []
        n = len(archive_paths)
        for i, p in enumerate(archive_paths):
            out = None
            if output_base is not None:
                out = Path(output_base) / Path(p).stem
            try:
                r = self.unpack(
                    p,
                    out,
                    classify=classify,
                    key=key,
                    report=report,
                    engine=engine,
                    include=include,
                    exclude=exclude,
                    progress=(
                        (lambda done, total, _i=i:
                            progress(_i * 1000 + done, n * 1000))
                        if progress
                        else None
                    ),
                )
            except UnpackerError as e:
                # 保留失败记录，让整批继续
                failed = UnpackResult(
                    archive_path=Path(p), engine_name="", output_dir=out
                )
                failed.warnings.append(str(e))
                results.append(failed)
                continue
            results.append(r)

        if report and output_base is not None:
            self._write_batch_report(Path(output_base), results)

        return results

    @staticmethod
    def _write_batch_report(base: Path, results: list[UnpackResult]) -> Path:
        """在 ``base`` 下写入批量解包汇总报告。"""
        base.mkdir(parents=True, exist_ok=True)
        payload = {
            "archives": len(results),
            "total_files": sum(r.total for r in results),
            "results": [r.to_dict(include_items=False) for r in results],
        }
        path = base / REPORT_FILENAME
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

