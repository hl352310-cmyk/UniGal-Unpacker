"""RealLive 引擎的 OVK 语音归档。

参考 GARbro `ArcFormats/RealLive/ArcOVK.cs`（MIT）。

结构：
    u32       count
    count×16  u32 size + u32 offset + u32 id + u32 unknown
    数据区：连续的 OGG Vorbis 流（未压缩）

条目名按 ``{归档名}#{id:05d}.ogg`` 生成——原归档不存文件名，
游戏脚本通过 (ovk 文件名, id) 定位语音。

`.nwk` 是同格式的 NWA 音频变体（索引 12 字节、扩展名 .nwa），
本模块仅支持 .ovk。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

MAX_ENTRIES = 1_000_000


class OvkError(ValueError):
    """OVK 归档格式错误。"""


@dataclass(frozen=True)
class OvkEntry:
    name: str
    offset: int
    size: int
    sound_id: int


@dataclass(frozen=True)
class OvkArchive:
    entries: list[OvkEntry]


def parse_ovk(data, base_name: str = "voice") -> OvkArchive:
    total = len(data)
    if total < 8:
        raise OvkError("OVK 归档过短")
    count = struct.unpack_from("<I", data, 0)[0]
    if not 0 < count < MAX_ENTRIES:
        raise OvkError(f"条目数异常: {count}")
    data_offset = 4 + count * 16
    if data_offset >= total:
        raise OvkError("索引区越界")

    entries: list[OvkEntry] = []
    for i in range(count):
        p = 4 + i * 16
        size, offset, sound_id, _unknown = struct.unpack_from("<IIII", data, p)
        if offset < data_offset or offset + size > total:
            raise OvkError(f"条目 {i} 越界 (off={offset:#x} size={size:#x})")
        entries.append(
            OvkEntry(
                name=f"{base_name}#{sound_id:05d}.ogg",
                offset=offset,
                size=size,
                sound_id=sound_id,
            )
        )
    return OvkArchive(entries=entries)


def extract(data, entry: OvkEntry) -> bytes:
    """返回原始 OGG 载荷（未压缩）。"""
    return bytes(data[entry.offset:entry.offset + entry.size])
