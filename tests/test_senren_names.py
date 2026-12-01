"""SenrenCxCrypt 文件名表恢复测试。"""

from __future__ import annotations

import io
import struct
import zlib

from unigal.engines.kirikiri import senren_names as sn

XP3_MAGIC = b"XP3\r\n \n\x1a\x8b\x67\x01"


def _build_archive(names: list[tuple[int, str]]) -> bytes:
    table = io.BytesIO()
    for h, name in names:
        nb = name.encode("utf-16-le")
        table.write(b"hnfn" + struct.pack("<qIh", 6 + len(nb), h, len(nb) // 2))
        table.write(nb)
    blob = zlib.compress(table.getvalue())

    true_off = 0x17 + 17
    # 迭代收敛 compressed index 的长度（offset 字段定长，长度通常两步稳定）
    comp = b""
    for _ in range(6):
        names_off = true_off + 17 + len(comp)
        idx = b"sen:" + struct.pack("<Q", 16) + struct.pack("<QI", names_off, len(table.getvalue())) + struct.pack("<I", len(blob))
        new_comp = zlib.compress(idx)
        if len(new_comp) == len(comp):
            comp = new_comp
            break
        comp = new_comp

    head = XP3_MAGIC + struct.pack("<Q", 0x17) + struct.pack("<I", 1)
    fake = b"\x80" + struct.pack("<Q", 0) + struct.pack("<Q", true_off)
    tail = b"\x01" + struct.pack("<QQ", len(comp), len(idx)) + comp
    return head + fake + tail + blob


class TestSenrenNames:
    def test_recover(self):
        names = [(0x70440946, "AppConfig.tjs"), (0x9A35B247, "fgimage/白狗a_info.txt")]
        arc = _build_archive(names)
        desc = sn.find_names_descriptor(arc)
        assert desc is not None
        got = sn.recover_names(arc, desc)
        assert got[0x70440946] == "AppConfig.tjs"
        assert got[0x9A35B247] == "fgimage/白狗a_info.txt"
        assert got[0] == "startup.tjs"  # shortcut

    def test_non_xp3(self):
        assert sn.find_names_descriptor(b"YPF\x00" + b"\x00" * 100) is None

    def test_empty_table(self):
        import pytest
        with pytest.raises(sn.SenrenNamesError):
            sn.recover_names(b"", (0, 0, 0))
