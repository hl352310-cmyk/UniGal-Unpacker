"""引擎抽象基类：定义每个引擎适配器必须实现的接口。

设计理念：
- 每个引擎适配器是一个插件，实现 ``EngineAdapter`` 接口。
- 通过 ``registry`` 自动发现并注册。
- ``orchestrator`` 只依赖抽象接口，不感知具体引擎。
"""

from __future__ import annotations

import abc
from pathlib import Path

from .models import UnpackResult


class EngineAdapter(abc.ABC):
    """所有引擎适配器的抽象基类。"""

    #: 引擎的唯一标识（小写、短横线分隔），如 "yu-ris"、"kirikiri"
    engine_id: str = ""

    #: 引擎的显示名，如 "YU-RIS"、"Kirikiri"
    display_name: str = ""

    #: 该引擎的封包扩展名（小写），如 ".ypf"、".xp3"
    extensions: tuple[str, ...] = ()

    @abc.abstractmethod
    def can_handle(self, path: Path) -> bool:
        """判断给定文件是否属于本引擎。

        应优先通过文件头 magic 判断，而非仅靠扩展名。
        """

    @abc.abstractmethod
    def unpack(
        self,
        archive_path: Path,
        output_dir: Path,
        *,
        classify: bool = True,
        progress=None,
    ) -> UnpackResult:
        """解包归档文件到输出目录。

        参数
        ----
        archive_path:
            归档文件路径。
        output_dir:
            输出目录（已创建）。
        classify:
            是否进行资源分类（事件 CG / 背景 / 立绘 ...）。
        progress:
            可选的回调 ``progress(done: int, total: int)`` 用于报告进度。
        """

    # -- 可选能力声明 -------------------------------------------------

    def supports_encryption(self) -> bool:
        """是否支持处理加密归档。默认 False。"""
        return False

    def __repr__(self) -> str:  # pragma: no cover
        return f"<EngineAdapter {self.engine_id} ({self.display_name})>"
