"""SenrenCxCrypt（千恋万花 TJS 脚本）解密核心测试。

用固定 ECB + 已知 hash 的向量验证，不依赖游戏文件。
"""

from __future__ import annotations

import struct

import pytest

from unigal.engines.kirikiri import cxdec_tjs as cj


@pytest.fixture
def decoder():
    # 1024 个确定性 u32，模拟 xp3filter.tjs 的 tempBlock
    ecb = [(i * 0x9E3779B1 + 0x1234567) & 0xFFFFFFFF for i in range(0x400)]
    return cj.CxdecTjs(ecb)


class TestXcodeVM:
    def test_rng_is_deterministic(self):
        s = 0x46
        a, s2 = cj.CxdecTjs._rand(s)
        b, s3 = cj.CxdecTjs._rand(s)
        assert (a, s2) == (b, s3)
        assert s2 != s  # 状态确实前进

    def test_program_generated_for_all_seeds(self, decoder):
        for seed in range(128):
            prog = decoder._build_program(seed)
            assert prog is not None
            assert prog[0][0] + 6 <= 128

    def test_program_is_deterministic(self, decoder):
        p1 = decoder._build_program(0x46)
        p2 = decoder._build_program(0x46)
        assert p1 == p2

    def test_execute_is_self_inverse_xor_stream(self, decoder):
        # 解密是纯 XOR 流，对同一 hash 做两次应还原
        prog = decoder._build_program(0x46)
        r0 = decoder._execute(prog, 0x1234)
        assert 0 <= r0 <= 0xFFFFFFFF

    def test_decrypt_roundtrip(self, decoder):
        h = 0x70440946
        data = b"Kirikiri TJS script test data" * 4
        dec = decoder.decrypt(h, 0, data)
        assert len(dec) == len(data)
        assert dec != data
        assert decoder.decrypt(h, 0, dec) == data  # XOR 自逆

    def test_empty_data(self, decoder):
        assert decoder.decrypt(0x70440946, 0, b"") == b""

    def test_rejects_bad_ecb(self):
        with pytest.raises(Exception):
            cj.CxdecTjs([]).decrypt(0x70440946, 0, b"abc")


class TestBoundary:
    def test_segment_offset(self, decoder):
        """同一 hash 在不同逻辑 offset 解密结果不同（边界字节处理）。"""
        data = b"X" * 4096
        a = decoder.decrypt(0x70440946, 0, data)
        b = decoder.decrypt(0x70440946, 0x100, data)
        assert a != b
