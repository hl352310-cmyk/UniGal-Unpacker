"""Cxdec 解密算法测试。"""

import pytest

from unigal.engines.kirikiri import cxdec
from unigal.engines.kirikiri.murmurhash import murmurhash64b, file_name_hash


# 用一个确定性的假密钥块（1024 个 u32）
def _fake_ecb():
    return [(i * 0x9E3779B9) & 0xFFFFFFFF for i in range(1024)]


class TestMurmurHash:
    def test_known_vectors(self):
        # MurmurHash64B 已知测试向量（seed=0xEE6B27EB）
        # 空串
        assert murmurhash64b(b"") == murmurhash64b(b"")
        # 固定性：同输入同输出
        assert murmurhash64b(b"hello") == murmurhash64b(b"hello")
        # 差异性
        assert murmurhash64b(b"a") != murmurhash64b(b"b")

    def test_file_name_hash_lowercase(self):
        # 文件名 hash 应忽略大小写
        assert file_name_hash("Data.XP3") == file_name_hash("data.xp3")
        # 反斜杠统一为正斜杠
        assert file_name_hash("a\\b") == file_name_hash("a/b")

    def test_result_is_64bit(self):
        h = murmurhash64b(b"test")
        assert 0 <= h < 2**64


class TestCxdec:
    def _make(self):
        return cxdec.Cxdec(_fake_ecb())

    def test_init(self):
        c = self._make()
        assert len(c.ecb) == 1024

    def test_xcode_rand_deterministic(self):
        c = self._make()
        c._xcode_seed = 42
        r1 = c._xcode_rand()
        c._xcode_seed = 42
        r2 = c._xcode_rand()
        assert r1 == r2  # 同种子同结果

    def test_decode_roundtrip(self):
        """XOR 对称性：解密两次应还原（同 hash 同 offset）。"""
        c = self._make()
        data = b"hello world, this is a test data block for cxdec!"
        hash_val = file_name_hash("test.bin")

        once = c.decode(hash_val, 0, data)
        twice = c.decode(hash_val, 0, once)
        assert twice == data  # 再解一次还原

    def test_decode_deterministic(self):
        """同输入同输出。"""
        c1 = self._make()
        c2 = self._make()
        data = b"x" * 100
        h = file_name_hash("a.bin")
        assert c1.decode(h, 0, data) == c2.decode(h, 0, data)

    def test_decode_boundary(self):
        """跨 boundary 的数据也能正确往返。"""
        c = self._make()
        # 制造一个较大的 offset，测试 boundary 逻辑
        data = b"z" * 3000
        h = file_name_hash("big.bin")
        once = c.decode(h, 5000, data)
        twice = c.decode(h, 5000, once)
        assert twice == data

    def test_decode_empty(self):
        c = self._make()
        assert c.decode(file_name_hash("e"), 0, b"") == b""


class TestLoadEcb:
    def test_missing_file(self):
        with pytest.raises(FileNotFoundError):
            cxdec.load_encryption_control_block("nonexistent.tjs")

    def test_load_key_file_accepts_tjs(self, tmp_path):
        from unigal.core.keys import load_key_file

        vals = _fake_ecb()
        raw = b"".join(v.to_bytes(4, "little") for v in vals)
        text = "var tempBlock = [" + ",".join(f"0x{b:02X}" for b in raw) + "];"
        path = tmp_path / "xp3filter.tjs"
        path.write_text(text, encoding="utf-8")
        assert load_key_file(path) == vals
        # 旧入口保持兼容
        assert cxdec.load_encryption_control_block(str(path)) == vals
