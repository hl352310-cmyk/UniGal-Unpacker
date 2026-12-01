"""BURIKO ARC20 归档解析、DSC Huffman 解压与 BSE 1.0 解密。

参考 GARbro ``ArcFormats/Ethornell/ArcBGI.cs``（MIT）。

ARC20 布局：
    header: "BURIKO ARC20" (12) + count(u32)
    index:  count × 128B，每条 name(0x60) + offset(u32) + size(u32) + ...
    data:   index_end 起，按条目 offset/size 定位

数据条目可能是：
    - DSC FORMAT 1.00\\0：Huffman 压缩（BgiDecoderBase）
    - BSE 1.0/1.1：前 64 字节加密，之后是 DSC 或其他内容
    - 原样数据
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

MAGIC = b"BURIKO ARC20"
HEADER_SIZE = 0x10
ENTRY_SIZE = 0x80
NAME_SIZE = 0x60
DSC_MAGIC = b"DSC FORMAT 1.00\0"
BSE_MAGIC = b"BSE 1."

# ---- rotation helpers -------------------------------------------------


def _rotl8(v: int, n: int) -> int:
    n &= 7
    return ((v << n) | (v >> (8 - n))) & 0xFF


def _rotr8(v: int, n: int) -> int:
    n &= 7
    return ((v >> n) | (v << (8 - n))) & 0xFF


def _rotr32(v: int, n: int) -> int:
    n &= 31
    return ((v >> n) | (v << (32 - n))) & 0xFFFFFFFF


@dataclass
class ArcEntry:
    name: str
    offset: int
    size: int


def is_arc20(head: bytes) -> bool:
    return head[:12] == MAGIC


def parse_arc(data) -> list[ArcEntry]:
    if len(data) < HEADER_SIZE or not is_arc20(bytes(data[:12])):
        raise ValueError("不是 BURIKO ARC20 归档")
    count = struct.unpack_from("<i", data, 12)[0]
    if not 0 <= count <= 0xFFFFF:
        raise ValueError(f"ARC20 条目数异常: {count}")
    base = HEADER_SIZE + ENTRY_SIZE * count
    if base > len(data):
        raise ValueError("ARC20 索引越界")
    out: list[ArcEntry] = []
    for i in range(count):
        off = HEADER_SIZE + i * ENTRY_SIZE
        raw_name = bytes(data[off:off + NAME_SIZE]).split(b"\0", 1)[0]
        name = raw_name.decode("cp932", errors="replace")
        rel = struct.unpack_from("<I", data, off + 0x60)[0]
        size = struct.unpack_from("<I", data, off + 0x64)[0]
        entry = ArcEntry(name=name, offset=base + rel, size=size)
        if entry.offset + entry.size > len(data):
            raise ValueError(f"ARC20 条目 {name!r} 越界")
        out.append(entry)
    return out


# ---- BSE 1.0 / 1.1 ----------------------------------------------------


class _BseGenerator100:
    def __init__(self, key: int):
        self.key = key & 0xFFFFFFFF

    def next_key(self) -> int:
        v = ((((self.key * 257) >> 8) + self.key * 97 + 23) ^ 0xA6CD9B75) & 0xFFFFFFFF
        self.key = _rotr32(v, 16)
        return self.key


class _BseGenerator101:
    def __init__(self, key: int):
        self.key = key & 0xFFFFFFFF

    def next_key(self) -> int:
        v = ((((self.key * 127) >> 7) + self.key * 83 + 53) ^ 0xB97A7E5C) & 0xFFFFFFFF
        self.key = _rotr32(v, 16)
        return self.key


def _decrypt_bse(header: bytearray, gen) -> None:
    decoded = [False] * 0x40
    for _ in range(0x40):
        dst = gen.next_key() & 0x3F
        while decoded[dst]:
            dst = (dst + 1) & 0x3F
        shift = gen.next_key() & 7
        right = (gen.next_key() & 1) == 0
        symbol = (header[dst] - gen.next_key()) & 0xFF
        header[dst] = _rotr8(symbol, shift) if right else _rotl8(symbol, shift)
        decoded[dst] = True


def strip_bse(content: bytes) -> bytes:
    """去掉 BSE 1.0/1.1 外层，返回内部数据。"""
    if len(content) < 0x50 or not content.startswith(BSE_MAGIC):
        return content
    version, _checksum = struct.unpack_from("<HH", content, 8)
    if version not in (0x100, 0x101):
        return content
    key = struct.unpack_from("<I", content, 0xC)[0]
    header = bytearray(content[0x10:0x50])
    gen = _BseGenerator101(key) if version == 0x101 else _BseGenerator100(key)
    _decrypt_bse(header, gen)
    return bytes(header) + content[0x50:]


# ---- DSC Huffman ------------------------------------------------------


class _MsbBitStream:
    def __init__(self, data: bytes, pos: int = 0):
        self.data = data
        self.pos = pos
        self.bit = 0

    def get_bit(self) -> int:
        if self.pos >= len(self.data):
            return -1
        byte = self.data[self.pos]
        v = (byte >> (7 - self.bit)) & 1
        self.bit += 1
        if self.bit == 8:
            self.bit = 0
            self.pos += 1
        return v

    def get_bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            b = self.get_bit()
            if b < 0:
                return -1
            v = (v << 1) | b
        return v


class _BgiDecoderBase(_MsbBitStream):
    def __init__(self, data: bytes, magic: int, key: int, pos: int = 0):
        super().__init__(data, pos)
        self.key = key & 0xFFFFFFFF
        self.magic = magic & 0xFFFFFFFF

    def update_key(self) -> int:
        v0 = 20021 * (self.key & 0xFFFF)
        v1 = self.magic | (self.key >> 16)
        v1 = (v1 * 20021 + self.key * 346 + (v0 >> 16)) & 0xFFFF
        self.key = ((v1 << 16) + (v0 & 0xFFFF) + 1) & 0xFFFFFFFF
        return v1 & 0xFF


class _HuffNode:
    __slots__ = ("parent", "code", "left", "right")

    def __init__(self, parent: bool = False, code: int = 0):
        self.parent = parent
        self.code = code
        self.left = 0
        self.right = 0


def _build_huffman_tree(codes: list[tuple[int, int]]) -> list[_HuffNode]:
    """codes: (code, depth) 已按 (depth, code) 排序。"""
    nodes = [_HuffNode() for _ in range(1023)]
    idx = [[0] * 512 for _ in range(2)]
    next_node = 1
    depth_nodes = 1
    depth = 0
    child = 0
    n = 0
    while n < len(codes):
        src = child
        child ^= 1
        existed = 0
        while n < len(codes) and codes[n][1] == depth:
            code, _ = codes[n]
            n += 1
            nodes[idx[src][existed]] = _HuffNode(False, code)
            existed += 1
        to_create = depth_nodes - existed
        for i in range(to_create):
            node = _HuffNode(True)
            node.left = next_node
            node.right = next_node + 1
            next_node += 2
            idx[child][i * 2] = node.left
            idx[child][i * 2 + 1] = node.right
            nodes[idx[src][existed + i]] = node
        depth += 1
        depth_nodes = to_create * 2
        if depth_nodes == 0:
            break
    return nodes


def decompress_dsc(content: bytes) -> bytes:
    """解压 ``DSC FORMAT 1.00\\0`` 数据。"""
    if not content.startswith(DSC_MAGIC):
        raise ValueError("不是 DSC FORMAT 1.00 数据")
    if len(content) < 0x20:
        raise ValueError("DSC 数据太短")
    # GARbro: magic = u16@0x10 << 16; key = u32@0x10（同一 dword）
    #          output_size = u32@0x14; dec_count = u32@0x18
    key = struct.unpack_from("<I", content, 0x10)[0]
    magic = struct.unpack_from("<H", content, 0x10)[0] << 16
    output_size = struct.unpack_from("<I", content, 0x14)[0]
    dec_count = struct.unpack_from("<I", content, 0x18)[0]
    dec = _BgiDecoderBase(content, magic, key, 0x20)

    codes: list[tuple[int, int]] = []
    for i in range(512):
        src = dec.data[dec.pos] if dec.pos < len(dec.data) else 0
        dec.pos += 1
        depth = (src - dec.update_key()) & 0xFF
        if depth:
            codes.append((i, depth))
    codes.sort(key=lambda x: (x[1], x[0]))
    nodes = _build_huffman_tree(codes)

    out = bytearray()
    for _ in range(dec_count):
        node = 0
        while nodes[node].parent:
            bit = dec.get_bit()
            if bit < 0:
                raise ValueError("DSC 位流提前结束")
            node = nodes[node].left if bit == 0 else nodes[node].right
        code = nodes[node].code
        if code >= 256:
            offset = dec.get_bits(12)
            if offset < 0:
                break
            count = (code & 0xFF) + 2
            offset += 2
            if offset > len(out):
                raise ValueError("DSC 回溯偏移越界")
            for _j in range(count):
                out.append(out[-offset])
        else:
            out.append(code)
    if len(out) != output_size:
        # 部分 DSC 的 output_size 只是上限，按实际输出返回
        pass
    return bytes(out)


def extract_entry(data, entry: ArcEntry) -> bytes:
    content = bytes(data[entry.offset:entry.offset + entry.size])
    if content.startswith(BSE_MAGIC):
        content = strip_bse(content)
    if content.startswith(DSC_MAGIC) and len(content) > 0x220:
        try:
            return decompress_dsc(content)
        except (ValueError, IndexError):
            return content
    return content
