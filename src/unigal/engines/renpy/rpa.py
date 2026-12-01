"""Ren'Py RPA 封包格式解析器。

格式（以 RPA-3.0 为主线）
------------------------
头部是一行 ASCII 文本（以换行结束）::

    RPA-3.0 <index_offset 十六进制> <key 十六进制>

索引位于 ``index_offset`` 处，是 **zlib 压缩的 pickle**，内容形如::

    [(name, offset, length), ...]

其中 ``offset`` 与 ``length`` 都先与 ``key`` 异或再存入；
``offset`` 是相对文件开头的绝对偏移。

版本差异
--------
``RPA-2.0``
    头部只有 ``index_offset``，索引内 ``offset``/``length`` 为明文。
``RPA-3.0``
    增加 ``key``，索引内的偏移与长度被异或混淆。
``RPA-3.2``
    结构与 3.0 相同，但**头部之前可能插入任意前缀字节**，
    因此头部不能在固定偏移处读取，需要扫描 ``RPA-`` 标记。

安全提示
--------
索引是 pickle，而 pickle 反序列化可以执行任意代码——一个恶意 ``.rpa``
足以在解包时获得代码执行能力。所以这里**不用** ``pickle.loads``，
改用白名单 :class:`_SafeUnpickler`：只放行 ``list``/``tuple``/``dict``/
``str``/``bytes``/``int`` 等纯数据类型，其余一律拒绝。
正常 RPA 索引只用到这些类型，白名单不影响功能。
"""

from __future__ import annotations

import io
import pickle
import re
import zlib
from dataclasses import dataclass

__all__ = [
    "HEADER_SCAN_LIMIT",
    "MAGIC",
    "RpaEntry",
    "RpaHeader",
    "extract_entry",
    "is_rpa",
    "parse_index",
    "read_header",
]

#: RPA 头部标记（版本号紧随其后，如 ``RPA-3.0``）
MAGIC = b"RPA-"

#: 合法的版本标记：``RPA-`` 后必须是 ``数字.数字``
_VERSION_RE = re.compile(rb"RPA-[0-9]\.[0-9]")

#: 头部扫描上限：3.2 的前缀通常只有几十字节，1 KiB 足够
HEADER_SCAN_LIMIT = 1024

#: 单行头部的最大长度（防御畸形文件导致的无界读取）
_HEADER_MAX_LEN = 256

#: pickle 允许的全局对象白名单（模块, 名字）
_ALLOWED_GLOBALS = frozenset(
    {
        ("builtins", "list"),
        ("builtins", "tuple"),
        ("builtins", "dict"),
        ("builtins", "str"),
        ("builtins", "bytes"),
        ("builtins", "int"),
        ("collections", "OrderedDict"),
    }
)


class _SafeUnpickler(pickle.Unpickler):
    """只允许纯数据类型的 Unpickler，阻断 pickle 代码执行。"""

    def find_class(self, module: str, name: str):  # noqa: D102
        if (module, name) in _ALLOWED_GLOBALS:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(
            f"拒绝反序列化 {module}.{name}：该类型不在安全白名单内"
        )


@dataclass(frozen=True)
class RpaHeader:
    """解析出的头部信息。"""

    #: 版本字符串，如 ``"RPA-3.0"``
    version: str
    #: 索引起始偏移（绝对）
    index_offset: int
    #: 索引混淆用的 key；2.0 为 0
    key: int
    #: 头部起始位置（3.2 可能不为 0）
    header_start: int = 0


@dataclass(frozen=True)
class RpaEntry:
    """索引中的一个文件。"""

    name: str
    offset: int
    length: int


def find_magic(data, limit: int = HEADER_SCAN_LIMIT) -> int:
    """在数据前 ``limit`` 字节内查找 ``RPA-x.y`` 版本标记，返回其偏移。

    只认 ``RPA-`` 后紧跟数字版本号的形式，避免把恰好含有 "RPA-"
    字样的普通文件误判成封包。

    找不到时抛出 ``ValueError``。
    """
    window = bytes(data[:limit])
    match = _VERSION_RE.search(window)
    if match is None:
        raise ValueError("不是 RPA 封包：未找到 RPA-x.y 版本标记")
    return match.start()


def is_rpa(data) -> bool:
    """判断数据是否像 RPA 封包（仅看头部标记）。"""
    try:
        find_magic(data)
    except ValueError:
        return False
    return True


def read_header(data) -> RpaHeader:
    """解析 RPA 头部。

    异常
    ----
    ValueError:
        缺少标记、格式异常或版本号不是十六进制偏移。
    """
    start = find_magic(data)
    chunk = bytes(data[start:start + _HEADER_MAX_LEN])
    nl = chunk.find(b"\n")
    if nl < 0:
        raise ValueError("RPA 头部缺少换行符，文件可能损坏")
    line = chunk[:nl].decode("ascii", "replace").strip()

    fields = line.split()
    if len(fields) < 2:
        raise ValueError(f"RPA 头部字段不足: {line!r}")

    version = fields[0]
    if not version.startswith("RPA-"):
        raise ValueError(f"RPA 版本标记异常: {version!r}")

    try:
        index_offset = int(fields[1], 16)
    except ValueError:
        raise ValueError(f"RPA 索引偏移不是十六进制: {fields[1]!r}") from None

    key = 0
    if len(fields) >= 3:
        try:
            key = int(fields[2], 16)
        except ValueError:
            raise ValueError(f"RPA key 不是十六进制: {fields[2]!r}") from None

    return RpaHeader(
        version=version,
        index_offset=index_offset,
        key=key,
        header_start=start,
    )


def parse_index(data, header: RpaHeader) -> list[RpaEntry]:
    """解析索引，返回条目列表。

    ``offset``/``length`` 已按 ``key`` 还原为真实值。
    """
    total = len(data)
    if not 0 < header.index_offset < total:
        raise ValueError(
            f"RPA 索引偏移越界: {header.index_offset}（文件共 {total} 字节）"
        )

    blob = bytes(data[header.index_offset:])
    try:
        raw = zlib.decompress(blob)
    except zlib.error:
        # 索引后面可能还跟着数据，用 decompressobj 容忍尾部多余字节
        try:
            raw = zlib.decompressobj().decompress(blob)
        except zlib.error as e:
            raise ValueError(f"RPA 索引解压失败: {e}") from e

    try:
        items = _SafeUnpickler(io.BytesIO(raw)).load()
    except pickle.UnpicklingError as e:
        raise ValueError(f"RPA 索引反序列化失败: {e}") from e
    except Exception as e:  # 畸形 pickle 可能抛各种异常
        raise ValueError(f"RPA 索引解析失败: {e}") from e

    if not isinstance(items, (list, tuple)):
        raise ValueError(f"RPA 索引结构异常：期望列表，实际 {type(items).__name__}")

    entries: list[RpaEntry] = []
    for idx, item in enumerate(items):
        if not isinstance(item, (list, tuple)) or len(item) != 3:
            raise ValueError(f"RPA 索引第 {idx} 项不是 (name, offset, length)")

        name, offset, length = item
        if isinstance(name, bytes):
            name = name.decode("utf-8", "replace")
        if not isinstance(name, str):
            raise ValueError(f"RPA 索引第 {idx} 项文件名类型异常: {type(name).__name__}")

        offset = int(offset)
        length = int(length)
        if header.key:
            offset ^= header.key
            length ^= header.key

        entries.append(
            RpaEntry(name=name.replace("\\", "/"), offset=offset, length=length)
        )

    return entries


def extract_entry(data, entry: RpaEntry) -> bytes:
    """按条目偏移取出原始字节。"""
    if entry.offset < 0 or entry.length < 0:
        raise ValueError(f"RPA 条目偏移为负: {entry.name}")
    end = entry.offset + entry.length
    if end > len(data):
        raise ValueError(
            f"RPA 条目越界: {entry.name}"
            f"（offset={entry.offset}, length={entry.length}, 文件 {len(data)} 字节）"
        )
    return bytes(data[entry.offset:end])
