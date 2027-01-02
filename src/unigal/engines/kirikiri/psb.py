"""PSB 容器解析（M2 引擎 / Yuzusoft ``.pimg``）。

PSB 是 M2 的通用序列化容器，柚子社等厂商把图片（TLG）、剧本、音频都装在里面。
``.pimg`` 就是「PSB 里放图片资源」的约定。

本模块有两层接口：

- **骨架 / 兼容层**：:func:`read_header` / :func:`parse_psb` /
  :func:`parse_tree` / :func:`parse_value_at` —— 定位资源块与读取值树
  （``.pimg`` 图层解析走这层，返回值保持历史形状）；
- **完整语义层**：:func:`parse_document` —— 支持 PSB v1–v4 的全部头部布局、
  键名表（v1 偏移表 / v2+ 前缀树 trie）、字符串池与全套值类型，
  返回解析后的值树（键为真实键名、字符串已解引用、资源块为字节）。

版本与头部
----------
::

    [0..4)   "PSB\\0"
    [4..6)   version (u16 LE)   1 / 2 / 3 / 4
    [6..8)   flags   (u16 LE)   bit0=头部过滤  bit1=正文过滤
    [8..)    u32 偏移字段（见 PSB_FIELDS，按版本截断/扩展）

头部长度：v1/v2 = 40、v3 = 44（多 1 个 Adler-32 校验和）、v4 = 56（再多 3 个
B-stream/额外块字段）。``flags & 1`` 时 @8 起的头部字段用 :func:`filter_stream`
（XorShift128 变体）逐字节异或，密钥由调用方给出（:func:`read_header` 的
``key`` 参数）；``flags & 2``（正文过滤）当前明确报错。

压缩壳（Shell）
---------------
PSB 外面还能再套一层压缩壳（FreeMote 称之为 Shell）。**``mdf`` 不是
「PSB v2」**，而是 M2 DeFlate 壳，壳里仍是正常的 PSB::

    mdf (小写)  [4..8) 原始大小(u32)  [8..)  zlib 流  [尾 4B 原始数据 Adler-32]
    PSZ         [4..8) 压缩后大小    [8..12) 原始大小(u32) [12..16) 0 [16..) zlib 流

:func:`unwrap_shell` 负责剥壳；各解析入口（``read_header`` / ``parse_psb`` /
``parse_tree`` / ``parse_value_at`` / ``parse_document``）都会先自动剥壳。
MT19937 加密的 ``.m`` 壳（按游戏生成密钥）、``mfl``（FastLZ）与 ``mxb`` 壳
不在支持范围。

关键偏移（实测验证，见 ``docs/PSB_FORMATS.md``）：

- ``string_offsets`` / ``string_data``：字符串表（NUL 结尾），值类型 0x15–0x18
  用索引引用它
- ``chunk_offsets`` / ``chunk_lengths`` / ``chunk_data``：资源块表；偏移**相对
  chunk_data**，首个块恒为 0，末块正好收尾（块间可能有对齐填充，故长度和
  ≤「文件尾 - chunk_data」）
- ``entries_table``：递归值树入口

整数编码（PSB 协议里到处用）
----------------------------
::

    值 b 的首字节 < 0x0C  ->  它本身就是数值（单字节）
    否则首字节为 0x0C + n ->  后接 n 字节小端整数

整数数组::

    [0x0C+n][count: n 字节小端][width_mark: u8][count 个定宽小端整数]
    width = width_mark - 0x0C

首字节同时表达 count 的宽度：0x0D 表示 count 占 1 字节（≤255 项），
0x0E 表示占 2 字节。实测 128 层的大 CG 用的就是 0x0E。``n=0``（首字节 0x0C）
表示空数组（后面仍有一个 width 字节）。
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from typing import Any, Iterator

__all__ = [
    "MAGIC",
    "MDF_MAGIC",
    "PSZ_MAGIC",
    "SHELL_MAGICS",
    "HEADER_SIZES",
    "FLAG_HEADER_FILTERED",
    "FLAG_BODY_FILTERED",
    "PSB_FIELDS",
    "SUPPORTED_VERSIONS",
    "PsbChunk",
    "PsbDocument",
    "PsbFormatError",
    "PsbHeader",
    "PsbIndex",
    "PsbResource",
    "compute_checksum",
    "filter_stream",
    "is_psb",
    "is_shell",
    "unwrap_shell",
    "iter_chunk_bytes",
    "parse_document",
    "parse_psb",
    "parse_value_at",
    "parse_tree",
    "read_header",
    "read_int",
    "read_int_array",
    "read_key_names",
    "read_strings",
]

#: PSB magic
MAGIC = b"PSB\x00"

#: M2 DeFlate 压缩壳 magic（壳内是压缩后的 PSB）
MDF_MAGIC = b"mdf\x00"

#: M2 另一变异体 PSZ 压缩壳 magic
PSZ_MAGIC = b"PSZ\x00"

#: 支持的压缩壳 magic（比较时忽略大小写）
SHELL_MAGICS = (MDF_MAGIC, PSZ_MAGIC)

#: 小写化的壳 magic 表（供忽略大小写匹配）
_SHELL_LOWER = tuple(m.lower() for m in SHELL_MAGICS)

#: 已支持解析的版本
SUPPORTED_VERSIONS = (1, 2, 3, 4)

#: 各版本固定头部长度（4 magic + 2 version + 2 flags + 若干 u32 偏移）
HEADER_SIZES = {1: 40, 2: 40, 3: 44, 4: 56}

#: 头部 flag 位：头部字段被 filter_stream 过滤
FLAG_HEADER_FILTERED = 0x0001

#: 头部 flag 位：非流区被 filter_stream 过滤（当前不支持）
FLAG_BODY_FILTERED = 0x0002

#: 头部 u32 字段（从 @8 起按顺序；按版本取前 8 / 9 / 12 个）。
#:
#: 字段含义来自 GMMan 的 PSB v4 规范并与 FreeMote 实现交叉核对：
#: ``header_length`` 是头部长度（v1 里兼作键名索引表偏移）、``key_names``
#: 是键名表（v1 为键名字符串区偏移，v2+ 为 trie 起点）、``string_offsets`` /
#: ``string_data`` 是字符串表、``chunk_*`` 是资源块表、``entries_table``
#: 是值树入口；v3 起多 ``checksum``，v4 再多三个额外块（B-stream）字段。
PSB_FIELDS = (
    "header_length",       # @8   v3/v4 恒为头长；v1 为键名索引表偏移
    "key_names",           # @12  键名表（v1 字符串区 / v2+ trie）
    "string_offsets",      # @16  字符串偏移表
    "string_data",         # @20  字符串池（NUL 结尾）
    "chunk_offsets",       # @24  块偏移数组（相对 chunk_data）
    "chunk_lengths",       # @28  块长度数组
    "chunk_data",          # @32  块数据区起点
    "entries_table",       # @36  递归值树入口
    "checksum",            # @40  [v3+] 头部 Adler-32 校验和
    "extra_chunk_offsets", # @44  [v4+] 额外块（B-stream）偏移数组
    "extra_chunk_lengths", # @48  [v4+] 额外块长度数组
    "extra_chunk_data",    # @52  [v4+] 额外块数据区起点
)

#: 头部长度（v3 默认值；历史上只支持 v3，保留该名字给旧调用方）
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
    flags: int = 0

    def field(self, name: str) -> int:
        return self.fields[name]


@dataclass(frozen=True)
class PsbChunk:
    """一个资源块。"""

    index: int
    #: 字符串池里对应的名字（如 ``"Aa"``），无名时为 None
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


class PsbResource(bytes):
    """资源块引用（值类型 0x19–0x1C / v4 的 0x22–0x25）。

    本体就是块字节（便于直接当 ``bytes`` 用），另带两个属性：
    ``index`` 是块号，``extra`` 为 True 表示 v4 的额外块（B-stream）。
    """

    index: int
    extra: bool

    def __new__(cls, data: bytes, index: int, extra: bool = False) -> "PsbResource":
        obj = super().__new__(cls, data)
        obj.index = index
        obj.extra = extra
        return obj


@dataclass(frozen=True)
class PsbDocument:
    """完整语义解析结果（见 :func:`parse_document`）。"""

    header: PsbHeader
    #: 键名表（值树对象里键索引指向这里）
    key_names: tuple[str, ...]
    #: 字符串表（值类型 0x15–0x18 用索引引用）
    strings: tuple[str, ...]
    #: 根值：通常是 dict（键为真实键名），也可能是 list（ArrayRoot 变体）
    root: Any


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
    用的是 ``0x0E``），只按 1 字节读会把计数读错。``0x0C`` 表示 count 占
    0 字节（恒为空数组），后面仍有一个 width 字节。
    """
    if pos >= len(data):
        raise PsbFormatError(f"数组越界: 位置 {pos} 已到文件尾")

    mark = data[pos]
    count_width = mark - _ARRAY_BASE
    if count_width < 0 or count_width > 8:
        raise PsbFormatError(
            f"位置 {pos} 不是整数数组（首字节 {mark:#x} 无法解释为计数宽度）"
        )

    count_end = pos + 1 + count_width
    if count_end + 1 > len(data):
        raise PsbFormatError("数组头部越界")

    count = int.from_bytes(data[pos + 1:count_end], "little") if count_width else 0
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
    """判断数据是否是 PSB 容器（只看 magic，不剥壳）。"""
    return bytes(data[:4]) == MAGIC


def is_shell(data) -> bool:
    """判断数据是否套了 M2 压缩壳（``mdf`` / ``PSZ``，忽略大小写）。"""
    return bytes(data[:4]).lower() in _SHELL_LOWER


def unwrap_shell(data) -> bytes:
    """剥掉 M2 压缩壳（``mdf`` / ``PSZ``），返回其中的 PSB 字节。

    非壳数据（含已是 PSB 的数据）原样返回。壳数据解压失败或长度与头部
    声明的原始大小不符时抛 :class:`PsbFormatError`。
    """
    head = bytes(data[:4])
    if head.lower() not in _SHELL_LOWER:
        return data
    raw = bytes(data)
    if head.lower() == MDF_MAGIC:
        # mdf：orig_size(u32) + zlib 流
        if len(raw) < 8:
            raise PsbFormatError(f"MDF 壳过短: {len(raw)} 字节")
        orig_size = struct.unpack_from("<I", raw, 4)[0]
        body_offset = 8
    else:
        # PSZ：comp_size(i32) + orig_size(u32) + 0(u32) + zlib 流
        if len(raw) < 16:
            raise PsbFormatError(f"PSZ 壳过短: {len(raw)} 字节")
        orig_size = struct.unpack_from("<I", raw, 8)[0]
        body_offset = 16
    try:
        out = zlib.decompress(raw[body_offset:])
    except zlib.error as e:
        raise PsbFormatError(f"M2 压缩壳 zlib 解压失败: {e}") from e
    if orig_size and len(out) != orig_size:
        raise PsbFormatError(
            f"压缩壳声明原始大小 {orig_size}，实际解出 {len(out)} 字节"
        )
    return out


def filter_stream(data, key: int = 0) -> bytes:
    """PSB 头部过滤流（XorShift128 变体）：逐字节 XOR，加解密同一函数。

    与 FreeMote ``PsbStreamContext`` 一致：初值 ``(123456789, 362436069,
    521288629, key)``，每 4 字节轮转一次生成新的 32 位密钥字，小端序逐字节
    XOR。``flags & FLAG_HEADER_FILTERED`` 时用于 @8 起的头部字段。
    """
    k1, k2, k3, k4 = 123456789, 362436069, 521288629, key & 0xFFFFFFFF
    cur = 0
    out = bytearray(data)
    for i, b in enumerate(out):
        if cur == 0:
            a = (k1 ^ ((k1 << 11) & 0xFFFFFFFF)) & 0xFFFFFFFF
            c = (a ^ k4 ^ ((a ^ (k4 >> 11)) >> 8)) & 0xFFFFFFFF
            k1, k2, k3, k4 = k2, k3, k4, c
            cur = c
        out[i] = b ^ (cur & 0xFF)
        cur >>= 8
    return bytes(out)


def _header_fields_plausible(fields: dict, total: int) -> bool:
    """粗检解出的头部字段是否落在文件内（用于过滤头自动判定）。

    ``checksum`` 是 Adler-32 哈希而非偏移，不参与越界检查。
    """
    if not fields:
        return False
    for name, value in fields.items():
        if name == "checksum":
            continue
        if name == "header_length":
            # 部分 v2 样本 HeaderLength 写 0
            if value > total:
                return False
        elif not (0 < value <= total):
            return False
    return fields.get("entries_table", 0) > 0


def _decode_header_body(data: bytes, version: int, flags: int, key: int) -> dict:
    """按版本读取头部 u32 字段；配置了头部过滤且原样不可信时按 key 解密。"""
    header_size = HEADER_SIZES[version]
    n_fields = 8 + (1 if version >= 3 else 0) + (3 if version >= 4 else 0)

    def parse(body: bytes) -> dict:
        return {
            PSB_FIELDS[i]: struct.unpack_from("<I", body, i * 4)[0]
            for i in range(n_fields)
        }

    body = bytes(data[8:header_size])
    fields = parse(body)
    if not (flags & FLAG_HEADER_FILTERED):
        return fields

    total = len(data)
    # 不可靠标志：部分样本（历史上见过的 0x00010003）置了位但头部其实没过滤。
    # 先看原样字段是否自洽，不自洽再按 key 解密；后者也不自洽则明确报错。
    if _header_fields_plausible(fields, total):
        return fields
    decrypted = parse(filter_stream(body, key))
    if _header_fields_plausible(decrypted, total):
        return decrypted
    raise PsbFormatError(
        "PSB 头部被过滤（flags=HEADER_FILTERED）且 key 无法解出合法头部；"
        "该文件的加密 key 需由调用方通过 key 参数提供"
    )


def read_header(data, *, key: int = 0) -> PsbHeader:
    """解析 PSB 头部（支持 v1–v4 与 M2 压缩壳）。

    头长按版本：v1/v2 = 40、v3 = 44（含 Adler-32 校验和）、v4 = 56（含额外块
    表字段）。``flags & FLAG_HEADER_FILTERED`` 时用 ``key`` 解过滤流。
    """
    data = unwrap_shell(data)
    if len(data) < 8:
        raise PsbFormatError(f"文件太小，不足 8 字节: {len(data)}")
    if not is_psb(data):
        raise PsbFormatError(f"不是 PSB 容器: magic={bytes(data[:4])!r}")

    version, flags = struct.unpack_from("<HH", data, 4)
    header_size = HEADER_SIZES.get(version)
    if header_size is None:
        raise PsbFormatError(
            f"不支持的 PSB 版本 {version}（已支持 {SUPPORTED_VERSIONS}）"
        )
    if len(data) < header_size:
        raise PsbFormatError(f"文件太小，不足 {header_size} 字节头部: {len(data)}")
    if flags & FLAG_BODY_FILTERED:
        raise PsbFormatError("PSB 正文被过滤（flags=BODY_FILTERED），暂不支持解密")

    fields = _decode_header_body(data, version, flags, key)
    return PsbHeader(version=version, fields=fields, flags=flags)


def compute_checksum(header: PsbHeader, fields: dict | None = None) -> int | None:
    """按 v3/v4 规范重算头部 Adler-32；v1/v2 无校验和返回 None。

    参与计算的字节：@8 起 8 个 u32 字段（v4 追加 3 个额外块字段），按小端
    拼接后取 ``zlib.adler32``——与 FreeMote ``PsbHeader.UpdateChecksum`` 一致。
    ``fields`` 可传改写后的字段字典（供写侧/测试用）。
    """
    f = header.fields if fields is None else fields
    if header.version < 3:
        return None
    names = list(PSB_FIELDS[:8])
    if header.version >= 4:
        names += ["extra_chunk_offsets", "extra_chunk_lengths", "extra_chunk_data"]
    buf = b"".join(struct.pack("<I", f[n] & 0xFFFFFFFF) for n in names)
    return zlib.adler32(buf) & 0xFFFFFFFF


def read_key_names(data, header: PsbHeader | None = None) -> tuple[str, ...]:
    """解码键名表（值树对象里键索引指向这里）。

    - v1：``@8 (header_length)`` 处是键名偏移数组，``@12 (key_names)`` 处是
      NUL 结尾的键名字符串区；
    - v2+：``@12 (key_names)`` 处依次是三张数组（字符偏移表 / trie 节点表 /
      键名根索引），按 FreeMote ``LoadNames`` 的逆链算法还原字符串。
    """
    if header is None:
        header = read_header(data)
    total = len(data)
    f = header.fields

    if header.version == 1:
        off = f["header_length"]
        blob = f["key_names"]
        if not (0 < off < total) or not (0 < blob < total):
            return ()
        offsets, _ = read_int_array(data, off)
        names: list[str] = []
        for o in offsets:
            start = blob + o
            if start >= total:
                names.append("")
                continue
            end = bytes(data).find(b"\x00", start)
            if end < 0:
                end = total
            names.append(bytes(data[start:end]).decode("utf-8", "replace"))
        return tuple(names)

    off = f["key_names"]
    if not (0 < off < total):
        return ()
    offsets, p = read_int_array(data, off)
    trie, p = read_int_array(data, p)
    roots, _ = read_int_array(data, p)
    out: list[str] = []
    limit = len(trie)
    for root in roots:
        if not (0 <= root < limit):
            out.append("")
            continue
        chars: list[int] = []
        cur = trie[root]
        steps = 0
        while cur != 0:
            steps += 1
            if cur >= limit or steps > limit:
                break
            nxt = trie[cur]
            if nxt >= len(offsets):
                break
            chars.append((cur - offsets[nxt]) & 0xFF)
            cur = nxt
        chars.reverse()
        out.append(bytes(chars).decode("utf-8", "replace"))
    return tuple(out)


def read_strings(data, header: PsbHeader | None = None) -> tuple[str, ...]:
    """读取字符串表（``@16`` 偏移数组 + ``@20`` NUL 结尾字符串池）。"""
    if header is None:
        header = read_header(data)
    f = header.fields
    total = len(data)
    off = f["string_offsets"]
    base = f["string_data"]
    if not (0 < off < total):
        return ()
    offsets, _ = read_int_array(data, off)
    out: list[str] = []
    for o in offsets:
        start = base + o
        if start >= total:
            out.append("")
            continue
        end = bytes(data).find(b"\x00", start)
        if end < 0:
            end = total
        out.append(bytes(data[start:end]).decode("utf-8", "replace"))
    return tuple(out)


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
    data = unwrap_shell(data)
    header = read_header(data)
    f = header.fields
    total = len(data)

    # 名字表：一组相对字符串池的字节偏移
    names: tuple[str, ...] = ()
    if 0 < f["string_offsets"] < total:
        try:
            offsets, _ = read_int_array(data, f["string_offsets"])
        except PsbFormatError:
            offsets = []
        strings_off = f["string_data"]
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
    data = unwrap_shell(data)
    header = read_header(data)
    start = header.field("entries_table")
    end = header.field("string_offsets")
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
    data = unwrap_shell(data)
    header = read_header(data)
    start = header.field("entries_table")
    end = header.field("string_offsets")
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


# --------------------------------------------------------------------------
# 完整语义解析（v1–v4）
# --------------------------------------------------------------------------
class _FullReader:
    """完整值树读取器：类型码与布局对齐 FreeMote ``PSB.Unpack``。

    与上面的 :class:`_TreeReader`（历史兼容层，``.pimg`` 图层解析在用）
    的区别：支持全部值类型（字符串/资源索引、浮点、List、v4 额外块）、
    v1 对象布局，并把键索引还原成键名、把字符串索引解引用成 ``str``。
    """

    def __init__(
        self,
        data: bytes,
        header: PsbHeader,
        key_names: tuple[str, ...],
        strings: tuple[str, ...],
    ) -> None:
        self.data = data
        self.header = header
        self.key_names = key_names
        self.strings = strings
        self._chunk_cache: tuple[list[int], list[int]] | None = None
        self._extra_cache: tuple[list[int], list[int]] | None = None

    def _array_at(self, pos: int) -> list[int]:
        if not (0 < pos < len(self.data)):
            return []
        try:
            values, _ = read_int_array(self.data, pos)
        except PsbFormatError:
            return []
        return values

    def _chunk_tables(self, extra: bool) -> tuple[list[int], list[int], int]:
        f = self.header.fields
        if extra:
            if self._extra_cache is None:
                self._extra_cache = (
                    self._array_at(f.get("extra_chunk_offsets", 0)),
                    self._array_at(f.get("extra_chunk_lengths", 0)),
                )
            offs, lens = self._extra_cache
            return offs, lens, f.get("extra_chunk_data", 0)
        if self._chunk_cache is None:
            self._chunk_cache = (
                self._array_at(f["chunk_offsets"]),
                self._array_at(f["chunk_lengths"]),
            )
        offs, lens = self._chunk_cache
        return offs, lens, f["chunk_data"]

    def _resource(self, index: int, extra: bool) -> PsbResource:
        offs, lens, base = self._chunk_tables(extra)
        if not (0 <= index < len(offs)) or index >= len(lens):
            kind = "额外块" if extra else "资源块"
            raise PsbFormatError(f"{kind}索引越界: #{index}（共 {len(offs)} 块）")
        start = base + offs[index]
        end = start + lens[index]
        if start < 0 or end > len(self.data):
            raise PsbFormatError(
                f"资源块 #{index} 越界: [{start}, {end})，文件 {len(self.data)} 字节"
            )
        return PsbResource(self.data[start:end], index, extra)

    def read(self, pos: int, depth: int = 0) -> tuple[Any, int]:
        """从 ``pos`` 读一个值，返回 ``(值, 结束位置)``。"""
        if depth > 64:
            raise PsbFormatError("值树嵌套过深（可能已损坏）")
        d = self.data
        total = len(d)
        if pos < 0 or pos >= total:
            raise PsbFormatError(f"值树越界: @{pos}（文件 {total} 字节）")
        code = d[pos]
        p = pos + 1

        def take(k: int) -> bytes:
            if p + k > total:
                raise PsbFormatError(
                    f"值树越界: @{pos} 类型码 {code:#x} 需要 {k} 字节，只剩 {total - p}"
                )
            return d[p:p + k]

        if code <= 0x03:  # None / Null / False / True
            if code <= 0x01:
                return None, p
            return code == 0x03, p
        if code == 0x04:  # NumberN0
            return 0, p
        if code <= 0x0C:  # NumberN1..N8
            k = code - 0x04
            return int.from_bytes(take(k), "little"), p + k
        if code <= 0x14:  # ArrayN1..N8（定宽整数数组）
            values, nxt = read_int_array(d, pos)
            return values, nxt
        if code <= 0x18:  # StringN1..N4（字符串索引）
            k = code - 0x14
            idx = int.from_bytes(take(k), "little")
            if idx >= len(self.strings):
                raise PsbFormatError(f"字符串索引越界: #{idx}（共 {len(self.strings)} 个）")
            return self.strings[idx], p + k
        if code <= 0x1C:  # ResourceN1..N4（资源块索引）
            k = code - 0x18
            idx = int.from_bytes(take(k), "little")
            return self._resource(idx, False), p + k
        if code == 0x1D:  # Float0
            return 0.0, p
        if code == 0x1E:  # Float
            return struct.unpack("<f", take(4))[0], p + 4
        if code == 0x1F:  # Double
            return struct.unpack("<d", take(8))[0], p + 8
        if code == 0x20:  # List：偏移数组 + 值区
            offsets, base = read_int_array(d, p)
            items: list[Any] = []
            end = base
            for off in offsets:
                v, e = self.read(base + off, depth + 1)
                items.append(v)
                end = max(end, e)
            return items, end
        if code == 0x21:  # Objects
            if self.header.version == 1:
                return self._object_v1(pos, depth)
            return self._object_v2(pos, depth)
        if code <= 0x25:  # ExtraChunkN1..N4（v4 额外块索引）
            k = code - 0x21
            idx = int.from_bytes(take(k), "little")
            return self._resource(idx, True), p + k
        raise PsbFormatError(f"未知值类型码 {code:#x} @{pos}")

    def _key_name(self, index: int) -> str:
        if 0 <= index < len(self.key_names):
            return self.key_names[index]
        return f"#{index}"

    def _object_v1(self, pos: int, depth: int) -> tuple[dict, int]:
        """v1 对象：偏移数组 + 值区里「键索引 token + 值 token」成对出现。"""
        d = self.data
        offsets, base = read_int_array(d, pos + 1)
        out: dict = {}
        end = base
        for off in offsets:
            kp = base + off
            if kp >= len(d):
                raise PsbFormatError(f"v1 对象键越界: @{kp}")
            kc = d[kp]
            if 0x11 <= kc <= 0x14:  # KeyNameN1..N4
                kw = kc - 0x10
            elif 0x05 <= kc <= 0x08:  # 少数写出端直接写 NumberN1..N4
                kw = kc - 0x04
            else:
                raise PsbFormatError(f"v1 对象键类型码异常: {kc:#x} @{kp}")
            if kp + 1 + kw > len(d):
                raise PsbFormatError(f"v1 对象键越界: @{kp}")
            key_idx = int.from_bytes(d[kp + 1:kp + 1 + kw], "little")
            value, e = self.read(kp + 1 + kw, depth + 1)
            out[self._key_name(key_idx)] = value
            end = max(end, e)
        return out, end

    def _object_v2(self, pos: int, depth: int) -> tuple[dict, int]:
        """v2+ 对象：键索引数组 + 值偏移数组 + 值区。"""
        d = self.data
        key_idxs, p = read_int_array(d, pos + 1)
        offsets, base = read_int_array(d, p)
        out: dict = {}
        end = base
        for key_idx, off in zip(key_idxs, offsets):
            value, e = self.read(base + off, depth + 1)
            out[self._key_name(key_idx)] = value
            end = max(end, e)
        return out, end


def parse_document(data, *, key: int = 0) -> PsbDocument:
    """完整语义解析 PSB（v1–v4，自动剥 M2 压缩壳）。

    返回 :class:`PsbDocument`：``header``（版本/标志/偏移表）、``key_names``、
    ``strings`` 与 ``root``。``root`` 里：

    - 对象 → ``dict``，键是解出的**键名**（键表缺项回退 ``"#索引"``）
    - 字符串索引 → ``str``（已按字符串表解引用）
    - 资源块索引 → :class:`PsbResource`（``bytes`` 子类，带 ``index`` / ``extra``）
    - List / 定宽整数数组 → ``list``
    - 数字 → ``int``；浮点 → ``float``；Null/None → ``None``；布尔 → ``bool``

    ``key`` 仅用于 ``flags`` 头部过滤（``FLAG_HEADER_FILTERED``）的文件；
    正文过滤（``FLAG_BODY_FILTERED``）会抛 :class:`PsbFormatError`。
    """
    raw = bytes(unwrap_shell(data))
    header = read_header(raw, key=key)
    key_names = read_key_names(raw, header)
    strings = read_strings(raw, header)
    start = header.field("entries_table")
    if not (0 < start < len(raw)):
        raise PsbFormatError(f"值树偏移非法: {start}")
    reader = _FullReader(raw, header, key_names, strings)
    root, _end = reader.read(start)
    return PsbDocument(
        header=header,
        key_names=key_names,
        strings=strings,
        root=root,
    )
