"""PSB v3 容器解析（M2 引擎 / Yuzusoft ``.pimg``）。

PSB 是 M2 的通用序列化容器，柚子社等厂商把图片（TLG）、剧本、音频都装在里面。
``.pimg`` 就是「PSB 里放图片资源」的约定。

本模块只解析**容器骨架**——头部偏移表、名字/字符串表、资源块表，
足以把里面的图片载荷完整取出来；完整的递归值树（对象/数组/内联资源）
暂未实现，那属于下一步。

文件布局
--------
::

    [0..4)    "PSB\\0"
    [4..8)    version (u32 LE)，本模块支持 3
    [8..44)   9 个 u32 偏移字段（见 PSB_FIELDS）
    ...       各张表
    ...       资源块数据（连续排列，靠表里的相对偏移定位）

实测（千恋万花 unencrypted 目录，3 个样本交叉验证）：

- ``chunk_offsets`` 存的是**相对 chunk_data 的偏移**，首个块恒为 0
- ``chunk_lengths`` 与偏移表一一对应，长度和恰好等于「文件尾 - chunk_data」
- 每个块开头是资源 magic（``TLG0.0`` / ``TLG5.0`` / ``TLG6.0`` / PNG / JPEG）

整数编码（PSB 协议里到处用）
----------------------------
::

    值 b 的首字节 < 0x0C  ->  它本身就是数值（单字节）
    否则首字节为 0x0C + n ->  后接 n 字节小端整数

整数数组::

    [0x0C+n][count: n 字节小端][width_mark: u8][count 个定宽小端整数]
    width = width_mark - 0x0C

首字节同时表达 count 的宽度：0x0D 表示 count 占 1 字节（≤255 项），
0x0E 表示占 2 字节。实测 128 层的大 CG 用的就是 0x0E。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Iterator

__all__ = [
    "MAGIC",
    "PSB_FIELDS",
    "SUPPORTED_VERSIONS",
    "PsbChunk",
    "PsbFormatError",
    "PsbHeader",
    "PsbIndex",
    "is_psb",
    "iter_chunk_bytes",
    "parse_psb",
    "parse_value_at",
    "parse_tree",
    "read_header",
    "read_int",
    "read_int_array",
]

#: PSB magic（v3）；旧版 v2 的 magic 是 ``MDF\0``，暂不支持
MAGIC = b"PSB\x00"

#: 目前验证过的版本
SUPPORTED_VERSIONS = (3,)

#: 头部 9 个 u32 字段的名字（顺序即文件中的顺序）。
#:
#: 这个顺序是**实测**出来的（千恋万花 3 个 pimg 交叉验证）：
#: ``@16`` 名字表、``@20`` 字符串池、``@24`` 块偏移、``@28`` 块长度、
#: ``@32`` 块数据起点、``@36`` 值树入口。``@8`` 与 ``@12`` 恒为 44，
#: ``@40`` 每个文件都不同（疑似校验值），这三位暂不使用。
PSB_FIELDS = (
    "offsets_table",       # @8   恒为 44
    "reserved_0",          # @12  恒为 44
    "names_table",         # @16  名字表（指向字符串池的偏移数组）
    "strings_table",       # @20  NUL 分隔的字符串池
    "chunk_offsets",       # @24  块偏移数组（相对 chunk_data）
    "chunk_lengths",       # @28  块长度数组
    "chunk_data",          # @32  块数据区起点
    "entries_table",       # @36  递归值树入口（暂未解析）
    "reserved_1",          # @40  每个文件不同，疑似校验
)

#: 头部长度 = 4(magic) + 4(version) + 9*4
HEADER_SIZE = 44

#: 整数数组首字节的基准：``0x0C + n`` 表示 count 占 n 字节
_ARRAY_BASE = 0x0C


class PsbFormatError(ValueError):
    """PSB 结构异常。"""


@dataclass(frozen=True)
class PsbHeader:
    """头部偏移表。"""

    version: int
    fields: dict

    def field(self, name: str) -> int:
        return self.fields[name]


@dataclass(frozen=True)
class PsbChunk:
    """一个资源块。"""

    index: int
    #: 在名字表中的名字（如 ``"Aa"``），无名时为 None
    name: str | None
    #: 相对 chunk_data 的偏移
    relative_offset: int
    #: 绝对偏移
    offset: int
    length: int

    @property
    def end(self) -> int:
        return self.offset + self.length


@dataclass(frozen=True)
class PsbIndex:
    """解析结果。"""

    header: PsbHeader
    names: tuple[str, ...]
    chunks: tuple[PsbChunk, ...]


# --------------------------------------------------------------------------
# 基础读取
# --------------------------------------------------------------------------
def read_int(data, pos: int) -> tuple[int, int]:
    """读取一个 PSB 整数，返回 ``(值, 下一个位置)``。"""
    if pos >= len(data):
        raise PsbFormatError(f"整数越界: 位置 {pos} 已到文件尾")

    b = data[pos]
    if b < 0x0C:
        return b, pos + 1

    width = b - 0x0C
    end = pos + 1 + width
    if end > len(data):
        raise PsbFormatError(
            f"整数越界: 位置 {pos} 声明 {width} 字节，但文件只剩 {len(data)-pos-1}"
        )
    return int.from_bytes(data[pos + 1:end], "little"), end


def read_int_array(data, pos: int) -> tuple[list[int], int]:
    """读取一个整数数组，返回 ``(值列表, 下一个位置)``。

    布局（实测）::

        [0x0C+n] [count: n 字节小端] [width_mark] [count 个定宽小端整数]

    首字节与整数编码同源：``0x0D`` = count 占 1 字节（最多 255 项），
    ``0x0E`` = count 占 2 字节。真实样本里两种都出现过（128 层的大 CG
    用的是 ``0x0E``），只按 1 字节读会把计数读错。
    """
    if pos >= len(data):
        raise PsbFormatError(f"数组越界: 位置 {pos} 已到文件尾")

    mark = data[pos]
    count_width = mark - _ARRAY_BASE
    if count_width <= 0 or count_width > 8:
        raise PsbFormatError(
            f"位置 {pos} 不是整数数组（首字节 {mark:#x} 无法解释为计数宽度）"
        )

    count_end = pos + 1 + count_width
    if count_end + 1 > len(data):
        raise PsbFormatError("数组头部越界")

    count = int.from_bytes(data[pos + 1:count_end], "little")
    width_mark = data[count_end]
    p = count_end + 1

    if count == 0:
        return [], p

    width = width_mark - 0x0C
    if width <= 0 or width > 8:
        raise PsbFormatError(
            f"数组元素宽度异常: {width}（标记 {width_mark:#x}，count={count}）"
        )

    need = count * width
    if p + need > len(data):
        raise PsbFormatError(
            f"数组越界: 需要 {need} 字节（{count} 个 × {width}），只剩 {len(data)-p}"
        )

    values = [
        int.from_bytes(data[p + i * width:p + (i + 1) * width], "little")
        for i in range(count)
    ]
    return values, p + need


# --------------------------------------------------------------------------
# 头部与索引
# --------------------------------------------------------------------------
def is_psb(data) -> bool:
    """判断数据是否是 PSB 容器（只看 magic）。"""
    return bytes(data[:4]) == MAGIC


def read_header(data) -> PsbHeader:
    """解析 44 字节头部。"""
    if len(data) < HEADER_SIZE:
        raise PsbFormatError(f"文件太小，不足 {HEADER_SIZE} 字节头部")
    if not is_psb(data):
        raise PsbFormatError(f"不是 PSB 容器: magic={bytes(data[:4])!r}")

    raw_version = struct.unpack_from("<I", data, 4)[0]
    # 高 16 位是标志位（实测 ATRI 的 pimg 是 0x00010003），版本号看低 16 位
    version = raw_version & 0xFFFF
    if version not in SUPPORTED_VERSIONS:
        raise PsbFormatError(
            f"不支持的 PSB 版本 {raw_version:#x}（已支持 {SUPPORTED_VERSIONS}）"
        )

    fields = {}
    for i, name in enumerate(PSB_FIELDS):
        fields[name] = struct.unpack_from("<I", data, 8 + i * 4)[0]

    return PsbHeader(version=version, fields=fields)


def _read_strings(data, offset: int, end: int) -> dict[int, str]:
    """读取以 NUL 分隔的字符串池，返回 ``{相对偏移: 字符串}``。

    ``end`` 是字符串池的上界——池后面紧跟着别的表，
    必须由调用方用「下一个表的偏移」界定，否则会把后续表当成字符串。
    """
    if offset <= 0 or offset >= len(data):
        raise PsbFormatError(f"字符串表偏移越界: {offset}")
    if end <= offset:
        return {}

    by_offset: dict[int, str] = {}
    pos = offset
    while pos < end:
        nul = data.find(b"\x00", pos, end)
        if nul < 0:
            break
        raw = bytes(data[pos:nul])
        if raw:
            by_offset[pos - offset] = raw.decode("utf-8", "replace")
        pos = nul + 1
    return by_offset


def parse_psb(data) -> PsbIndex:
    """解析 PSB 容器骨架，返回名字表与资源块列表。

    只读取定位资源块所必需的信息；不解析递归值树。
    """
    header = read_header(data)
    f = header.fields
    total = len(data)

    # 名字表：一组相对字符串池的字节偏移
    names: tuple[str, ...] = ()
    if 0 < f["names_table"] < total:
        try:
            offsets, _ = read_int_array(data, f["names_table"])
        except PsbFormatError:
            offsets = []
        strings_off = f["strings_table"]
        if offsets and 0 < strings_off < total:
            # 字符串池上界 = 池之后最近的一张表
            later = [
                v
                for v in (
                    f["chunk_offsets"],
                    f["chunk_lengths"],
                    f["chunk_data"],
                    f["entries_table"],
                )
                if strings_off < v <= total
            ]
            pool_end = min(later) if later else total
            by_offset = _read_strings(data, strings_off, pool_end)
            names = tuple(by_offset.get(o, "") for o in offsets)

    # 资源块表
    if not (0 < f["chunk_lengths"] < total):
        raise PsbFormatError(f"chunk_lengths 偏移非法: {f['chunk_lengths']}")

    lengths, _ = read_int_array(data, f["chunk_lengths"])
    if not lengths:
        return PsbIndex(header=header, names=names, chunks=())

    if 0 < f["chunk_offsets"] < total:
        relatives, _ = read_int_array(data, f["chunk_offsets"])
    else:
        # 偏移表缺失时按长度累加推出（对单块文件等价）
        relatives, acc = [], 0
        for ln in lengths:
            relatives.append(acc)
            acc += ln

    if len(relatives) != len(lengths):
        raise PsbFormatError(
            f"块偏移数({len(relatives)})与长度数({len(lengths)})不一致"
        )

    base = f["chunk_data"]
    if not (0 < base <= total):
        raise PsbFormatError(f"chunk_data 偏移非法: {base}")

    chunks: list[PsbChunk] = []
    for i, (rel, ln) in enumerate(zip(relatives, lengths)):
        offset = base + rel
        if offset < 0 or offset + ln > total:
            raise PsbFormatError(
                f"块 {i} 越界: offset={offset}, length={ln}, 文件 {total} 字节"
            )
        name = names[i] if i < len(names) else None
        chunks.append(
            PsbChunk(
                index=i,
                name=name,
                relative_offset=rel,
                offset=offset,
                length=ln,
            )
        )

    return PsbIndex(header=header, names=names, chunks=tuple(chunks))


def iter_chunk_bytes(data, index: PsbIndex) -> Iterator[tuple[PsbChunk, bytes]]:
    """按块产出 ``(块信息, 载荷字节)``。"""
    for chunk in index.chunks:
        yield chunk, bytes(data[chunk.offset:chunk.end])


# --------------------------------------------------------------------------
# 值树
# --------------------------------------------------------------------------
#: 标量类型码 -> 载荷字节数（0 表示无载荷，值为类型码本身）
_SCALAR_SIZE = {
    0x00: 0, 0x01: 0, 0x02: 0, 0x03: 1,
    0x04: 1, 0x05: 1, 0x06: 2, 0x07: 2, 0x08: 4,
    0x09: 1, 0x0A: 1, 0x0B: 1,
    0x15: 1, 0x19: 1, 0x38: 4,
}

#: 对象标记
_OBJECT_MARK = 0x21


class _TreeReader:
    """值树读取器（带边界检查）。"""

    def __init__(self, buf: bytes, base: int = 0) -> None:
        self.buf = buf
        self.p = 0
        self.base = base
        #: 顶层对象每个键对应值的 ``(起, 止)`` 位置
        self.root_spans: dict[int, tuple[int, int]] = {}

    def _need(self, n: int) -> None:
        if self.p + n > len(self.buf):
            raise PsbFormatError(
                f"值树越界: @{self.base + self.p} 需要 {n} 字节，剩 {len(self.buf) - self.p}"
            )

    def u8(self) -> int:
        self._need(1)
        v = self.buf[self.p]
        self.p += 1
        return v

    def raw(self, n: int) -> bytes:
        self._need(n)
        v = self.buf[self.p:self.p + n]
        self.p += n
        return v

    def psb_int(self) -> int:
        b = self.u8()
        if b < 0x0C:
            return b
        return int.from_bytes(self.raw(b - 0x0C), "little")

    def value(self, depth: int = 0):
        if depth > 64:
            raise PsbFormatError("值树嵌套过深（可能已损坏）")
        code = self.u8()

        if code == _OBJECT_MARK:
            return self.obj(depth)

        if 0x0C < code <= 0x14:                 # 整数数组
            count = int.from_bytes(self.raw(code - 0x0C), "little")
            if count == 0:
                return []
            if count > len(self.buf):
                raise PsbFormatError(f"数组 count 异常: {count}")
            width = self.u8() - 0x0C
            if not 1 <= width <= 8:
                raise PsbFormatError(f"数组元素宽度异常: {width}")
            return [
                int.from_bytes(self.raw(width), "little") for _ in range(count)
            ]

        if code == 0x20:                        # 定宽字面量
            cw = self.u8() - 0x0C
            if not 1 <= cw <= 8:
                raise PsbFormatError(f"字面量计数宽度异常: {cw}")
            count = int.from_bytes(self.raw(cw), "little")
            if count > len(self.buf):
                raise PsbFormatError(f"字面量长度异常: {count}")
            width = self.u8() - 0x0C
            if not 0 <= width <= 8:
                raise PsbFormatError(f"字面量元素宽度异常: {width}")
            return self.raw(count * width)

        size = _SCALAR_SIZE.get(code)
        if size is None:
            raise PsbFormatError(f"未知值类型码 {code:#x} @{self.base + self.p - 1}")
        if size == 0:
            return code
        return int.from_bytes(self.raw(size), "little")

    def obj(self, depth: int = 0) -> dict:
        """对象 = 键数 + 键宽 + 键数组 + 偏移表 + 值区。"""
        count = self.psb_int()
        if count > 4096:
            raise PsbFormatError(f"对象键数异常: {count}")

        key_width = self.u8() - 0x0C
        if count and not 1 <= key_width <= 8:
            raise PsbFormatError(f"键宽异常: {key_width}")

        keys = [
            int.from_bytes(self.raw(key_width), "little") for _ in range(count)
        ] if count else []

        offsets = self.value(depth + 1)
        if not isinstance(offsets, list) or len(offsets) != count:
            raise PsbFormatError(
                f"对象偏移表异常: 键 {count} 个，偏移 {offsets!r}"
            )

        value_area = self.p
        out: dict = {}
        spans: dict[int, tuple[int, int]] = {}
        end = self.p
        for key, off in zip(keys, offsets):
            self.p = value_area + off
            start = self.p
            out[key] = self.value(depth + 1)
            spans[key] = (start, self.p)
            end = max(end, self.p)
        if depth == 0:
            self.root_spans = spans
        self.p = end
        return out


def parse_value_at(data, offset: int):
    """解析文件中 ``offset`` 处的单个值（用于层对象这类「游离」数据）。"""
    header = read_header(data)
    start = header.field("entries_table")
    end = header.field("names_table")
    if not (start <= offset < end):
        raise PsbFormatError(f"偏移 {offset} 不在值树区间 [{start}, {end}) 内")
    reader = _TreeReader(bytes(data[start:end]), base=start)
    reader.p = offset - start
    return reader.value()


def parse_tree(data, *, with_spans: bool = False):
    """解析 PSB 的递归值树，返回顶层对象。

    键是**数字 ID**（PSB 未在文件里保存键名字符串，键 ID 由写入顺序动态分配），
    因此语义需要按值的形状推断，见 :mod:`.pimg`。

    已用 50 个真实 ``.pimg`` 验证：解析恰好消费完树区间，无剩余、无越界。

    参数
    ----
    with_spans:
        为 ``True`` 时额外返回 ``{键: (起, 止)}``（相对值树起点的字节位置），
        用于定位「偏移表」这类需要知道落盘位置的值。
    """
    header = read_header(data)
    start = header.field("entries_table")
    end = header.field("names_table")
    total = len(data)
    if not (0 < start < total):
        raise PsbFormatError(f"值树偏移非法: {start}")
    if not (start < end <= total):
        end = total

    reader = _TreeReader(bytes(data[start:end]), base=start)
    tree = reader.value()
    if not isinstance(tree, dict):
        raise PsbFormatError(f"值树根节点不是对象: {type(tree).__name__}")
    if with_spans:
        return tree, reader.root_spans
    return tree
