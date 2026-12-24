"""引擎抽象基类：定义每个引擎适配器必须实现的接口。

设计理念：
- 每个引擎适配器是一个插件，实现 ``EngineAdapter`` 接口。
- 通过 ``registry`` 自动发现并注册。
- ``orchestrator`` 只依赖抽象接口，不感知具体引擎。

能力声明：
- 适配器通过 ``capabilities`` 声明自己支持的能力（加密、图层合成等）。
- 编排器据此决定是否需要向用户索取密钥、是否启用合成等。
"""

from __future__ import annotations

import abc
from pathlib import Path
from typing import Any, Iterable

from .models import ArchiveEntry, Capability, UnpackResult


class EngineAdapter(abc.ABC):
    """所有引擎适配器的抽象基类。"""

    #: 引擎的唯一标识（小写、短横线分隔），如 "yu-ris"、"kirikiri"
    engine_id: str = ""

    #: 引擎的显示名，如 "YU-RIS"、"Kirikiri"
    display_name: str = ""

    #: 该引擎的封包扩展名（小写），如 ".ypf"、".xp3"
    extensions: tuple[str, ...] = ()

    #: 本适配器声明支持的能力集合
    capabilities: frozenset[Capability] = frozenset()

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
        key: Any = None,
        filters: Any = None,
        debug_layers: bool = False,
        debug_boxes: bool = False,
    ) -> UnpackResult:
        """解包归档文件到输出目录。

        注：各适配器的 ``classify`` 默认值并不统一（如 yuris / renpy /
        buriko / g00 / owp / pac / pak / reallive / kirikiri 默认 ``True``，
        keypak / kif / lac / ovk 默认 ``False``），迁移到 v1.5.0 时刻意保持
        原行为以兼容既有调用方；显式传 ``classify=`` 可消除差异。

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
        key:
            可选的解密密钥 / 解密器对象。仅当声明了
            :attr:`Capability.ENCRYPTION` 时才需要。
        filters:
            可选的 :class:`unigal.core.filters.FilterSpec`，
            通过 ``filters.keep(归档内路径)`` 决定某文件是否解包。
            ``None`` 表示全部解包。
        debug_layers:
            输出分层解析明细（坐标/层序/尺寸），写入 ``result.layers_debug``。
        debug_boxes:
            在合成图上给每个图层画红框，便于定位贴错的零件。
        """

    # -- 能力查询 -----------------------------------------------------

    def supports(self, capability: Capability) -> bool:
        """查询是否支持某项能力。"""
        return capability in self.capabilities

    def supports_encryption(self) -> bool:
        """是否支持处理加密归档。默认 False。

        等价于 ``supports(Capability.ENCRYPTION)``，保留作为便捷方法。
        """
        return self.supports(Capability.ENCRYPTION)

    def required_key(self) -> bool:
        """解包当前归档是否需要密钥。

        默认返回 ``supports_encryption()``；加密引擎可覆盖此方法，
        在未加密归档时返回 False 以避免向用户索取密钥。
        """
        return self.supports_encryption()

    # -- 可选钩子 -----------------------------------------------------

    def iter_classifiers(self) -> Iterable[Any]:
        """返回本引擎使用的分类器（可迭代）。

        .. deprecated:: 1.5.0
           历史上用于向编排器暴露分类器；如今分类在适配器内部通过
            ``core.sink.OutputSink(classifier=...)`` 完成，编排器不再
           调用本方法。**仅为向后兼容保留，请勿在新适配器中覆盖**；
            未来大版本可能删除。

        默认返回空，表示使用通用分类或无分类。适配器可覆盖，
        返回一系列接受「归档内路径」并返回 :class:`ResourceKind`
        的可调用对象。
        """
        return ()

    def list_entries(
        self, archive_path: Path, *, key: Any = None
    ) -> list[ArchiveEntry]:
        """只解析索引，列出归档内文件，不解包。

        用于 ``unigal list`` 这类预览场景——不必落盘就能看清包结构。
        默认实现抛出 :class:`NotImplementedError`，由编排器转换为
        友好的错误提示；能力允许的引擎应覆盖本方法。
        """
        raise NotImplementedError(
            f"引擎 {self.display_name or self.engine_id} 暂不支持内容列举"
        )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<EngineAdapter {self.engine_id} ({self.display_name})>"
