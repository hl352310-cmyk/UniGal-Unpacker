"""HXV4 解密核心测试（DripValue VM + filter state）。"""

from __future__ import annotations

import json
import struct
import tempfile
from pathlib import Path

import pytest

from unigal.engines.kirikiri import hxv4_crypto as hc

DATA = Path(__file__).parent / "data"


@pytest.fixture
def program():
    return hc.DripProgram.load(DATA / "drip_program_test.json")


class TestDripProgram:
    def test_load(self, program):
        assert len(program.lanes) == 128
        assert len(program.holder_words) == 6

    def test_get64(self, program):
        # 测试 lane 全部是 STOP，结果恒为 0
        assert program.get64(0) == 0
        assert program.get64(0xFFFFFFFF) == 0

    def test_build_filter_state(self, program):
        state = program.build_filter_state(0x12345678, 1)
        assert len(state) == 48
        assert state[44] == 1  # bulk key 存在
        assert state[45] == 0  # 非 null 模式

    def test_open_flag_0_xors_holder(self, program):
        s1 = program.build_filter_state(0x12345678, 1)
        s2 = program.build_filter_state(0x12345678, 0)
        # holder_words 全 0，所以两种 flag 结果应相同
        assert s1 == s2

    def test_rejects_bad_lane_count(self):
        with pytest.raises(hc.Hxv4Error, match="128"):
            hc.DripProgram(holder_words=[0] * 6, context_u32=[], lanes=[])


class TestFilterRuntimeState:
    def test_bulk_xor(self, program):
        state = program.build_filter_state(0x12345678, 1)
        fs = hc.FilterRuntimeState(state)
        # split=0，全部走 boundary1；bulk key 全是 0，boundary 也全是 0
        # 所以数据会被 boundary 的 rotated key（key_byte=0→0xA5）异或
        data = bytearray(b"\x00" * 16)
        fs.apply(data, 0)
        assert any(b != 0 for b in data)

    def test_empty_data(self, program):
        fs = hc.FilterRuntimeState(program.build_filter_state(1, 1))
        fs.apply(bytearray(), 0)  # 不应抛异常

    def test_rejects_short_seed(self):
        with pytest.raises(hc.Hxv4Error, match="48"):
            hc.FilterRuntimeState(b"\x00" * 10)


class TestKeyLoading:
    def test_drip_program_json_passthrough(self):
        from unigal.core.keys import load_key_file

        p = DATA / "drip_program_test.json"
        result = load_key_file(p)
        assert isinstance(result, str)
        assert Path(result) == p
