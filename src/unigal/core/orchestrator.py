"""编排器：调度整个解包流程。

负责：
1. 自动识别引擎
2. 创建输出目录
3. 调用对应引擎适配器解包
4. 汇总结果
"""

from __future__ import annotations

from pathlib import Path

from .models import UnpackResult
from .registry import EngineRegistry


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
        """
        archive_path = Path(archive_path)
        if not archive_path.is_file():
            raise UnpackerError(f"文件不存在: {archive_path}")

        adapter = self.registry.detect(archive_path)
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

        result = adapter.unpack(
            archive_path,
            output_dir,
            classify=classify,
            progress=progress,
            key=key,
        )
        result.archive_path = archive_path
        result.engine_name = adapter.display_name
        result.output_dir = output_dir
        return result

    def unpack_many(
        self,
        archive_paths: list[str | Path],
        output_base: str | Path | None = None,
        *,
        classify: bool = True,
        progress=None,
    ) -> list[UnpackResult]:
        """批量解包多个归档文件。"""
        results: list[UnpackResult] = []
        for i, p in enumerate(archive_paths):
            out = None
            if output_base is not None:
                out = Path(output_base) / Path(p).stem
            r = self.unpack(
                p,
                out,
                classify=classify,
                progress=(
                    (lambda done, total, _i=i, _n=len(archive_paths):
                        progress and progress(_i * 1000 + done, _n * 1000))
                    if progress
                    else None
                ),
            )
            results.append(r)
        return results
