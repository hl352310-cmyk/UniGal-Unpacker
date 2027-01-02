"""落盘结果收集器：把「路径分配 + 写盘 + 构造结果 + 推进进度」收拢在一处。

为什么需要它
------------
v1.4.x 之前，十几个引擎适配器各自抄了同一段样板：清洗路径、去重、
建目录、写文件、构造 :class:`ResourceItem`、累加 ``skipped`` / ``failed``、
回调 ``progress``。样板重复带来过几类真实事故：

- 有的引擎写盘失败被吞掉只记 warning，用户拿到残缺包却显示「成功」
- 有的引擎进度漏 tick，GUI 进度条卡在 99%
- 有的引擎忘了 ``ensure_parent``，遇到子目录条目直接 ``FileNotFoundError``
- 重名去重各自 ``new`` 一个 :class:`PathAllocator`，同一包内重名后缀不一致

:class:`OutputSink` 把这些步骤收敛为一份**语义固定**的实现：写盘异常
一律向上抛，只有适配器自己捕获后显式调 :meth:`OutputSink.fail` 才记
``failed``；进度回调的次数、参数、顺序由 ``progress_base`` /
``progress_on_skip`` / ``progress_on_error`` 三个开关控制。1.5.0 迁移时
这些开关逐位复刻 v1.4.6 各适配器的历史行为（见 ``docs/SINK_BASELINE.md``）；
1.6.0 起全部统一为 ``progress_base=1``、``progress_on_skip=True``、
``progress_on_error=True``，见 ``docs/SINK_CONTRACT.md``。

刻意不迁入 sink 的例外
----------------------
以下逻辑**留在** ``engines/kirikiri/__init__.py``，不通过 sink 落盘，
原因是它们生成的文件名并不来自归档内条目名，而是由解码结果派生：

- ``_write_composites``：按分层信息合成 ``<stem>_composed[_<组>].png``
- ``_try_decode_tlg``：TLG 解码后写到 ``<原名>.png``
- ``_try_decode_pimg``：PSB 容器拆块写到 ``<名>_<块名>.png``，并在全部
  块成功时删除原始 ``.pimg``（依赖原路径，不能由 allocator 重新分配）

这些函数之间存在「先写原文件、再决定是否删原文件、item 指向首个 PNG」
的耦合，搬进 sink 只会把特例泄进通用层；它们各自的写盘失败同样不吞
（由外层 `future.result()` 抛出）。1.5.1 为 `_write_composites` 补齐了与
`_try_decode_pimg` 一致的路径清洗与去重护栏，并由
``tests/test_kirikiri_composites.py`` 锁死内容级契约。
sink 不持有 mmap ``data``，也不设置 ``result.output_dir``——1.6.0 起该字段
由所有适配器统一设置，与 :class:`Orchestrator` 的行为保持一致。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

from .models import ResourceItem, ResourceKind, UnpackResult
from .paths import PathAllocator

__all__ = ["OutputSink"]

#: 资源分类器签名：归档内路径 -> 资源类别
Classifier = Callable[[str], ResourceKind]


class OutputSink:
    """单次解包的落盘出口。

    参数
    ----
    output_dir:
        输出根目录。所有路径都经 :class:`PathAllocator` 清洗，保证落在其内。
    result:
        结果对象；``items`` / ``skipped`` / ``failed`` / ``warnings`` 直接写它。
    classify:
        是否对每个条目做资源分类。
    filters:
        可选筛选器（提供 ``keep(name) -> bool``）；``None`` 表示全部保留。
    progress:
        可选回调 ``progress(done, total)``。
    total:
        条目总数，原样传给 ``progress``。
    classifier:
        可选分类器；仅在 ``classify`` 为真且未显式指定 ``kind`` 时调用。
    progress_base:
        ``tick(i)`` 调用 ``progress(i + progress_base, total)``。
        迭代变量从 0 开始（``enumerate(entries)``）时传 1（默认）；
        从 1 开始（``enumerate(entries, 1)``）时传 0。
    progress_on_skip:
        :meth:`skip` / 未显式指定 ``tick`` 时是否推进进度。
    progress_on_error:
        :meth:`fail` / 未显式指定 ``tick`` 时是否推进进度。
    """

    def __init__(
        self,
        output_dir: Path,
        result: UnpackResult,
        *,
        classify: bool = True,
        filters: Any = None,
        progress: Optional[Callable[[int, int], None]] = None,
        total: int = 0,
        classifier: Optional[Classifier] = None,
        progress_base: int = 1,
        progress_on_skip: bool = True,
        progress_on_error: bool = False,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.result = result
        self.classify = classify
        self.filters = filters
        self.total = total
        self._classifier = classifier
        self._progress = progress
        self._progress_base = progress_base
        self._progress_on_skip = progress_on_skip
        self._progress_on_error = progress_on_error
        # 单个 allocator：同一包内重名冲突统一追加 (1)/(2)...，
        # 且目录创建缓存跨文件复用，避免每文件一次 mkdir。
        self._alloc = PathAllocator(self.output_dir)

    # -- 筛选与进度 ---------------------------------------------------

    def keep(self, name: str) -> bool:
        """``filters`` 是否保留该条目；``filters is None`` 时恒为 True。"""
        if self.filters is None:
            return True
        return bool(self.filters.keep(name))

    def tick(self, i: int) -> None:
        """按 ``i`` 与 ``progress_base`` 回调进度（无 progress 时无操作）。"""
        if self._progress is None:
            return
        self._progress(i + self._progress_base, self.total)

    # -- 低层落盘 -----------------------------------------------------

    def allocate(self, name: str) -> Path:
        """分配安全且不重名的输出路径，并确保父目录存在。"""
        path = self._alloc.allocate(name)
        self._alloc.ensure_parent(path)
        return path

    def write_bytes(self, path: Path, content: bytes) -> None:
        """写文件。**不吞异常**：磁盘满/权限错误必须让调用方看到。"""
        Path(path).write_bytes(content)

    def make_item(
        self,
        name: str,
        path: Path,
        *,
        size: Optional[int] = 0,
        uncompressed_size: Optional[int] = None,
        compressed: bool = False,
        metadata: Optional[dict] = None,
        kind: Optional[ResourceKind] = None,
    ) -> ResourceItem:
        """构造 ``ResourceItem`` 并追加到 ``result.items``。

        ``uncompressed_size`` 为 ``None`` 时取 ``size``。
        ``kind`` 显式传入时忽略分类器；否则 ``classify`` 为真且提供了
        ``classifier`` 时调用之，再不满足则为 ``OTHER``。
        """
        if size is None:
            size = 0
        if uncompressed_size is None:
            uncompressed_size = size
        if kind is None:
            if self.classify and self._classifier is not None:
                kind = self._classifier(name)
            else:
                kind = ResourceKind.OTHER
        item = ResourceItem(
            original_name=name,
            path=path,
            kind=kind,
            size=size,
            uncompressed_size=uncompressed_size,
            compressed=compressed,
            metadata=dict(metadata) if metadata else {},
        )
        self.result.items.append(item)
        return item

    # -- 高层组合 -----------------------------------------------------

    def write(
        self,
        i: int,
        name: str,
        content: bytes,
        *,
        size: Optional[int] = None,
        uncompressed_size: Optional[int] = None,
        compressed: bool = False,
        metadata: Optional[dict] = None,
        kind: Optional[ResourceKind] = None,
        tick: bool = True,
    ) -> ResourceItem:
        """分配路径 → 写盘 → 记录 item → 推进进度。

        ``size`` 为 ``None`` 时取 ``len(content)``。写盘失败会直接抛出，
        此时 item 不会进入 ``result.items``，也不会推进进度。
        """
        if size is None:
            size = len(content)
        out_path = self.allocate(name)
        self.write_bytes(out_path, content)
        item = self.make_item(
            name,
            out_path,
            size=size,
            uncompressed_size=uncompressed_size,
            compressed=compressed,
            metadata=metadata,
            kind=kind,
        )
        if tick:
            self.tick(i)
        return item

    def skip(self, i: int, *, tick: Optional[bool] = None) -> None:
        """记一次「被筛选跳过」；``tick=None`` 时遵循 ``progress_on_skip``。"""
        self.result.skipped += 1
        if tick is None:
            tick = self._progress_on_skip
        if tick:
            self.tick(i)

    def fail(self, i: int, message: str, *, tick: Optional[bool] = None) -> None:
        """记一次「单条目失败」：warnings 记文案、failed 加一。

        文案由调用方拼好传入（逐字保持迁移前的措辞）。
        ``tick=None`` 时遵循 ``progress_on_error``。
        """
        self.result.warnings.append(message)
        self.result.failed += 1
        if tick is None:
            tick = self._progress_on_error
        if tick:
            self.tick(i)
