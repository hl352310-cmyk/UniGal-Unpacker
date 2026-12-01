"""YPF 格式解析与 YU-RIS 适配器测试。"""

import struct

import pytest

from unigal.engines.yuris import ypf
from unigal.engines.yuris.classify import classify
from unigal.core.models import ResourceKind


def _build_ypf(entries):
    """构造一个最小 YPF 字节流用于测试。

    entries: list of (name_bytes, filetype, compressed, content_bytes)
    """
    filecount = len(entries)
    # 先构造索引，再构造数据区
    index = bytearray()
    data = bytearray()

    # 预留头部
    header_size = 0x20
    index_pos = header_size

    entry_records = []
    data_offset = 0

    for name, ft, comp, content in entries:
        comp_content = content
        if comp:
            import zlib
            comp_content = zlib.compress(content)
        # 记录数据区偏移（先占位，后面回填）
        entry_records.append({
            "name": name,
            "ft": ft,
            "comp": comp,
            "orig_len": len(content),
            "comp_len": len(comp_content),
            "content": comp_content,
        })

    # 数据区从 index 结束处开始
    data_start = header_size + sum(
        4 + 1 + len(r["name"]) + 1 + 1 + 4 + 4 + 4 + 4 + 4
        for r in entry_records
    )

    pos = 0
    for r in entry_records:
        # nameHash 占位
        index += struct.pack("<I", 0)
        # name_len（加密）
        lb = r["name"]
        ln = len(lb)
        # 找到对称的加密长度字节（反向查表）
        enc_len = None
        for k, v in ypf.LEN_TABLE.items():
            if v == ln:
                enc_len = k ^ 0xFF
                break
        if enc_len is None:
            enc_len = ln ^ 0xFF
        index += bytes([enc_len])
        # name XOR 0xFF
        index += bytes(b ^ 0xFF for b in lb)
        index += bytes([r["ft"]])
        index += bytes([r["comp"]])
        index += struct.pack("<I", r["orig_len"])
        index += struct.pack("<I", r["comp_len"])
        index += struct.pack("<I", data_start + pos)
        index += struct.pack("<I", 0)  # extra
        index += struct.pack("<I", 0)  # crc
        pos += r["comp_len"]

    # 数据区
    for r in entry_records:
        data += r["content"]

    index_end = data_start

    header = bytearray()
    header += b"YPF\x00"
    header += struct.pack("<I", 0x1E1)  # version
    header += struct.pack("<I", filecount)
    header += struct.pack("<I", index_end)
    header += b"\x00" * 16

    return bytes(header) + bytes(index) + bytes(data)


class TestYpfParse:
    def test_parse_simple(self):
        content = b"hello world"
        data = _build_ypf([
            (b"test.txt", 0, 0, content),
        ])
        entries, idx_end = ypf.parse_ypf(data)
        assert len(entries) == 1
        assert entries[0].decoded_name == "test.txt"
        assert entries[0].orig_len == len(content)

    def test_parse_compressed(self):
        content = b"x" * 1000
        data = _build_ypf([
            (b"img.png", 2, 1, content),
        ])
        entries, _ = ypf.parse_ypf(data)
        raw, was_comp = ypf.extract_entry(data, entries[0])
        assert was_comp is True
        assert raw == content

    def test_is_ypf(self):
        assert ypf.is_ypf(b"YPF\x00" + b"\x00" * 100)
        assert not ypf.is_ypf(b"XP3\r\n \n\x1a")


class TestClassify:
    def test_event_cg(self):
        # 目录层级表达分类（真实结构）
        assert classify("cg/ev/ev_ere_02_11.png") == ResourceKind.EVENT_CG
        # 兼容拼接前缀变体
        assert classify("cg_ev_ere_02_14.png") == ResourceKind.EVENT_CG

    def test_background(self):
        assert classify("cg/bg/bg_003b.png") == ResourceKind.BACKGROUND
        assert classify("cg_bg_001a.png") == ResourceKind.BACKGROUND

    def test_character(self):
        assert classify("cg/st/01_tou_1001a.png") == ResourceKind.CHARACTER
        assert classify("01_tou_st_tou01_1001a.png") == ResourceKind.CHARACTER

    def test_system_ui(self):
        assert classify("cg/thumb_cg/ev_ere_20_01.png") == ResourceKind.SYSTEM_UI
        assert classify("cg/tr/ysr012.png") == ResourceKind.SYSTEM_UI
        assert classify("cgsys_main_button_1.png") == ResourceKind.SYSTEM_UI

    def test_audio(self):
        assert classify("bgm/bgm_001.ogg") == ResourceKind.AUDIO

    def test_script(self):
        assert classify("ysbin/ysc.ybn") == ResourceKind.SCRIPT


class TestYuRisAdapter:
    """YU-RIS 适配器端到端：覆盖 _extract_all 与 list_entries。"""

    def _archive(self, tmp_path):
        from unigal.engines.yuris import YuRisAdapter
        p = tmp_path / "data.ypf"
        p.write_bytes(_build_ypf([
            (b"cg\\bg\\bg001.png", 0, False, b"BG-DATA"),
            (b"cg\\ev\\ev001.png", 0, True, b"EV-DATA" * 20),
        ]))
        return p, YuRisAdapter()

    def test_list_entries(self, tmp_path):
        p, adapter = self._archive(tmp_path)
        entries = adapter.list_entries(p)
        assert len(entries) == 2
        assert entries[0].name == "cg/bg/bg001.png"
        assert entries[1].compressed is True

    def test_unpack(self, tmp_path):
        from unigal import Orchestrator, default_registry
        p, _ = self._archive(tmp_path)
        out = tmp_path / "out"
        r = Orchestrator(default_registry()).unpack(p, out)
        assert r.engine_name == "YU-RIS"
        assert r.total == 2
        assert (out / "cg" / "bg" / "bg001.png").read_bytes() == b"BG-DATA"
        assert (out / "cg" / "ev" / "ev001.png").read_bytes() == b"EV-DATA" * 20

    def test_unpack_with_filter(self, tmp_path):
        from unigal.core.filters import FilterSpec
        p, adapter = self._archive(tmp_path)
        out = tmp_path / "out"
        r = adapter.unpack(p, out, filters=FilterSpec(include=["*bg*"]))
        assert r.total == 1
        assert r.skipped == 1
        assert (out / "cg" / "bg" / "bg001.png").exists()

    def test_unpack_no_classify(self, tmp_path):
        p, adapter = self._archive(tmp_path)
        out = tmp_path / "out"
        r = adapter.unpack(p, out, classify=False)
        assert all(item.kind is ResourceKind.OTHER for item in r.items)

    def test_can_handle(self, tmp_path):
        p, adapter = self._archive(tmp_path)
        assert adapter.can_handle(p) is True
        bad = tmp_path / "bad.ypf"
        bad.write_bytes(b"NOPE" + b"\x00" * 40)
        assert adapter.can_handle(bad) is False
