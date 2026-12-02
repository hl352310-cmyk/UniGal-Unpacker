"""CatSystem2 的 KIF/INT 归档（灰色的果实等 Frontwing 游戏）。

参考：GARbro ArcINT.cs、TriggersTools.CatSystem2 wiki、
UsefulUnpack crates/int-core（均为开源实现）。

结构：
    magic "KIF\\0" + u32 count + count × 72 字节索引（64B 名字 + u32 offset + u32 size）
    第一项为 "__key__.dat"，其 size 字段是 Blowfish 密钥的 seed。

解密：
    file_key = MT19937(seed).rand().to_le_bytes()
    每条索引的 (offset+i, size) 用 Blowfish ECB 解密（小端 u32 半字视图）
    载荷同样用 Blowfish ECB 流解密

文件名混淆（Beaufort cipher）依赖 V_CODE2 派生的 table_seed。
本实现**不需要 V_CODE2**：对每个条目独立暴力 52 个 shift，
用扩展名白名单 + 可读性评分选出正确文件名。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from .blowfish import Blowfish
from .mt import MT19937

MAGIC = b"KIF\0"
RECORD = 72
NAME_FIELD = 64

# Beaufort 字母表（GARbro DecipherName）
_FWD = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_REV = bytes(reversed(_FWD))

# 常见扩展名白名单（用于暴力破解文件名评分）
_EXTENSIONS = {
    ".xml", ".txt", ".csv", ".ini", ".dat", ".png", ".jpg", ".jpeg",
    ".hg3", ".hg2", ".anm", ".ogg", ".wav", ".bin", ".lua", ".def",
    ".cst", ".cstl", ".fes", ".zt", ".mp3", ".bmp", ".tga", ".psb",
}


class KifError(ValueError):
    """KIF 归档格式错误。"""


@dataclass(frozen=True)
class KifEntry:
    name: str
    offset: int
    size: int
    name_confidence: float = 0.0


@dataclass(frozen=True)
class KifArchive:
    entries: list[KifEntry]
    encrypted: bool


def _dec_name(raw: bytes, shift: int) -> bytes:
    out = bytearray(raw)
    k = shift
    for i, c in enumerate(out):
        j = _REV.find(c)
        if j >= 0:
            j2 = j - (k % 52)
            if j2 < 0:
                j2 += 52
            out[i] = _REV[51 - j2]
        k += 1
    return bytes(out)


def _best_name(raw: bytes) -> tuple[str, float]:
    """暴力 52 个 shift，按扩展名白名单 + 可读性评分。"""
    best = ("", -1.0)
    for shift in range(52):
        name = _dec_name(raw, shift).decode("latin-1")
        name = name.split("\0", 1)[0]
        ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        score = (3.0 if ext in _EXTENSIONS else 0.0)
        score += sum(1 for c in name if c.isalnum() or c in "._-") / max(len(name), 1)
        if score > best[1]:
            best = (name, score)
    return best


def _file_key(seed: int) -> bytes:
    return struct.pack("<I", MT19937(seed).rand())


def is_kif(data) -> bool:
    try:
        parse_kif(data, verify=False)
        return True
    except (KifError, struct.error, ValueError, IndexError):
        return False


def parse_kif(data, *, verify: bool = True) -> KifArchive:
    total = len(data)
    if total < 8 or bytes(data[:4]) != MAGIC:
        raise KifError("不是 KIF 归档")
    count = struct.unpack_from("<I", data, 4)[0]
    if not 0 < count < 2_000_000:
        raise KifError(f"条目数异常: {count}")
    if 8 + count * RECORD > total:
        raise KifError("索引区越界")

    first = bytes(data[8:8 + NAME_FIELD]).split(b"\0", 1)[0]
    encrypted = first == b"__key__.dat"
    bf = None
    if encrypted:
        seed = struct.unpack_from("<I", data, 8 + NAME_FIELD + 4)[0]
        bf = Blowfish(_file_key(seed))

    entries: list[KifEntry] = []
    for i in range(count):
        pos = 8 + i * RECORD
        raw = bytes(data[pos:pos + NAME_FIELD]).split(b"\0", 1)[0]
        off, size = struct.unpack_from("<II", data, pos + NAME_FIELD)
        if encrypted:
            if i == 0:
                continue  # __key__.dat 本身不是可提取文件
            off = (off + i) & 0xFFFFFFFF
            off, size = struct.unpack("<II", bf.decipher_block(struct.pack("<II", off, size)))
            name, conf = _best_name(raw)
        else:
            name = raw.decode("cp932", errors="replace")
            conf = 1.0
        if verify and off + size > total:
            raise KifError(f"条目 {name!r} 越界 (off={off:#x} size={size:#x})")
        entries.append(KifEntry(name=name, offset=off, size=size, name_confidence=conf))
    return KifArchive(entries=entries, encrypted=encrypted)


# Blowfish 初始化（key schedule）很慢，按 seed 缓存实例。
# 不能用 id(data)：mmap/bytes 对象释放后 id 会被复用，导致命中错误 key。
_BF_CACHE: dict[int, Blowfish] = {}


def extract(data, entry: KifEntry, archive: KifArchive | None = None) -> bytes:
    """提取条目；加密归档需要传入 archive 以取得 Blowfish 实例。"""
    raw = bytes(data[entry.offset:entry.offset + entry.size])
    if archive is None or not archive.encrypted:
        return raw
    seed = struct.unpack_from("<I", data, 8 + NAME_FIELD + 4)[0]
    bf = _BF_CACHE.get(seed)
    if bf is None:
        bf = Blowfish(_file_key(seed))
        _BF_CACHE[seed] = bf
    return bf.decipher_stream(raw)
