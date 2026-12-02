"""CatSystem2 KIF/INT 归档测试。"""

from __future__ import annotations

import struct

import pytest

from unigal import KifAdapter, default_registry
from unigal.engines.kif import blowfish, kif, mt


class TestMT19937:
    def test_classic_seeding_fingerprint(self):
        m = mt.MT19937(4357)
        assert [m.rand() for _ in range(3)] == [2867219139, 1585203162, 3113124129]

    def test_deterministic(self):
        a = [mt.MT19937(7).rand() for _ in range(2)]
        b = [mt.MT19937(7).rand() for _ in range(2)]
        assert a == b


class TestBlowfish:
    def test_standard_vector_le_view(self):
        bf = blowfish.Blowfish(bytes.fromhex("fedcba9876543210"))
        assert bf.decipher_block(bytes.fromhex("0D474ADE6A100014")) == bytes.fromhex("0123456789abcdef")

    def test_stream_is_deterministic(self):
        key = b"testkey"
        data = bytes(range(30))  # 30 = 8*3 + 6，末尾 6 字节应原样保留
        a = blowfish.Blowfish(key).decipher_stream(data)
        b = blowfish.Blowfish(key).decipher_stream(data)
        assert a == b
        assert len(a) == len(data)
        assert a[24:] == data[24:]  # 尾部不足 8 字节原样保留


class TestNameCracking:
    def test_beaufort_shift(self):
        raw = b"KWJQASQFL.Luq"
        name, conf = kif._best_name(raw)
        assert name.upper() == "NAMETABLE.CSV"
        assert conf > 3.5

    def test_known_names(self):
        for raw, want in [
            (b"lgacRP.dfL", "cglist.dat"),
            (b"qmT.PZZ", "adv.xml"),
            (b"aYNL.FPP", "hist.xml"),
            (b"qmT.PZZ", "adv.xml"),  # 重复验证确定性
        ]:
            name, _ = kif._best_name(raw)
            assert name.lower() == want.lower()


class TestKifAdapter:
    def test_registered(self):
        assert "kif" in {a.engine_id for a in default_registry().all()}

    def test_can_handle(self, tmp_path):
        """用合成 KIF 归档验证，不依赖本机游戏样本。"""
        import struct

        # 最小明文 KIF：magic + count=1 + 一条 72B 记录
        raw = bytearray(b"KIF\0" + struct.pack("<I", 1))
        raw += b"test.txt".ljust(64, b"\0") + struct.pack("<II", 72, 8)
        p = tmp_path / "test.int"
        p.write_bytes(bytes(raw))
        assert KifAdapter().can_handle(p)
        # 非 KIF 应返回 False
        other = tmp_path / "other.int"
        other.write_bytes(b"NOPE" + b"\0" * 80)
        assert not KifAdapter().can_handle(other)
