"""数据模型：解包过程中用到的核心数据结构。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


class ResourceKind(str, Enum):
    """资源类别（跨引擎统一的分类维度）。"""

    EVENT_CG = "event_cg"        # 事件 CG
    BACKGROUND = "background"     # 背景
    CHARACTER = "character"       # 角色立绘
    SYSTEM_UI = "system_ui"       # 系统 / UI
    MISC = "misc"                 # 杂项 / 无法归类
    AUDIO = "audio"               # 音频
    VIDEO = "video"               # 视频
    SCRIPT = "script"             # 剧本 / 文本
    OTHER = "other"               # 其他


class Capability(str, Enum):
    """引擎适配器可声明的能力。"""

    #: 支持处理加密归档（需额外提供密钥/解密器）
    ENCRYPTION = "encryption"
    #: 支持图层合成（立绘/CG 分层重组为完整图）
    LAYER_COMPOSITING = "layer_compositing"
    #: 支持增量/部分解包（只解指定文件）
    SELECTIVE_EXTRACTION = "selective_extraction"


@dataclass
class ArchiveEntry:
    """归档索引中的单个条目（尚未解包出来的文件）。

    与 :class:`ResourceItem` 的区别：``ResourceItem`` 描述「已经落盘的文件」，
    带本地路径与分类；``ArchiveEntry`` 只描述「包里有什么」，
    用于 ``unigal list`` 这类不解包的预览场景。
    """

    # 归档内路径（已统一为正斜杠）
    name: str
    # 归档内实际占用大小（字节）
    size: int = 0
    # 解压后大小（字节）
    uncompressed_size: int = 0
    # 是否压缩存储
    compressed: bool = False
    # 引擎特定信息（偏移、文件类型等）
    metadata: dict = field(default_factory=dict)

    @property
    def extension(self) -> str:
        """小写扩展名（不含点），无扩展名时返回空串。"""
        base = self.name.rsplit("/", 1)[-1]
        return base.rsplit(".", 1)[-1].lower() if "." in base else ""


@dataclass
class ResourceItem:
    """单个解包出的资源。"""

    # 归档内原始文件名（相对路径，使用正斜杠）
    original_name: str
    # 解包后的本地路径
    path: Path
    # 资源类别
    kind: ResourceKind = ResourceKind.OTHER
    # 原始大小（字节）
    size: int = 0
    # 解压后大小（字节），压缩格式时才有意义
    uncompressed_size: int = 0
    # 是否被压缩存储
    compressed: bool = False
    # 附加元数据（引擎特定信息）
    metadata: dict = field(default_factory=dict)


@dataclass
class UnpackResult:
    """一次解包任务的结果汇总。"""

    # 解包的归档文件路径
    archive_path: Path
    # 识别出的引擎
    engine_name: str
    # 解出的资源列表
    items: list[ResourceItem] = field(default_factory=list)
    # 输出目录
    output_dir: Optional[Path] = None
    # 警告信息
    warnings: list[str] = field(default_factory=list)
    # 被筛选规则跳过、未解包的文件数
    skipped: int = 0
    # 单个条目失败（提取/写盘异常）计数，不影响其他条目
    failed: int = 0
    # 调试信息：分层解析出的图层表（--debug-layers 时填充）
    layers_debug: list[dict] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.items)

    def count_by_kind(self) -> dict[ResourceKind, int]:
        counts: dict[ResourceKind, int] = {}
        for item in self.items:
            counts[item.kind] = counts.get(item.kind, 0) + 1
        return counts

    # -- 序列化 -------------------------------------------------------

    def to_dict(self, *, include_items: bool = True) -> dict:
        """转换为可 JSON 序列化的字典。

        参数
        ----
        include_items:
            是否包含逐文件明细。归档很大时明细可能上万条，
            只关心汇总时可设为 False。
        """
        data: dict = {
            "archive": str(self.archive_path),
            "engine": self.engine_name,
            "output_dir": str(self.output_dir) if self.output_dir else None,
            "total": self.total,
            "counts": {k.value: v for k, v in self.count_by_kind().items()},
            "warnings": list(self.warnings),
            "skipped": self.skipped,
        }
        if include_items:
            data["items"] = [
                {
                    "name": item.original_name,
                    "path": str(item.path),
                    "kind": item.kind.value,
                    "size": item.size,
                    "uncompressed_size": item.uncompressed_size,
                    "compressed": item.compressed,
                    "metadata": item.metadata,
                }
                for item in self.items
            ]
        return data

    def write_report(self, path: Path) -> Path:
        """把本次解包结果写成 JSON 报告，返回报告路径。"""
        import json

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

