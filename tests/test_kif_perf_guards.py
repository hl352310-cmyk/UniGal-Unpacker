"""kif 性能优化的正确性护栏。

2026-12-03 对 kif 做了三处提速（85.7s -> 9.1s）：
  1. decipher_stream 的字节反转从 Python 逐块循环改为 numpy 向量化
  2. _dec_name 的名字查表从 bytes.find 改为 256 项预计算索引
  3. 索引解析的逐条 decipher_block 改为批量解密

这三处都是"结果必须逐字节不变"的等价改写。若将来有人改回去、改错边界
或改动阈值，普通测试不会报错（性能测试又跑不出来），所以这里把不变量
固化成断言。全部纯合成数据，不依赖真实游戏文件。
"""

from __future__ import annotations

import pytest

from unigal.engines.kif import blowfish as bf_mod
from unigal.engines.kif.blowfish import _FAST_BF, Blowfish
from unigal.engines.kif.kif import (
    _EXTENSIONS,
    _REV,
    _REV_INDEX,
    _best_name,
    _dec_name,
)

KEY = b"kif-perf-guard-key"


def _reference_dec_name(raw: bytes, shift: int) -> bytes:
    """优化前实现：逐字节 bytes.find 线性查表。作为对照基准。"""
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


def _reference_best_name(raw: bytes) -> tuple[str, float]:
    """优化前实现：无快速路径、无剪枝的完整 52-shift 爆破。"""
    best = ("", -1.0)
    for shift in range(52):
        name = _reference_dec_name(raw, shift).decode("latin-1")
        name = name.split("\0", 1)[0]
        ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        score = 3.0 if ext in _EXTENSIONS else 0.0
        score += sum(1 for c in name if c.isalnum() or c in "._-") / max(len(name), 1)
        if score > best[1]:
            best = (name, score)
    return best


class TestDecipherStreamEquivalence:
    """numpy 路径必须与纯 Python 路径逐字节一致（含阈值边界）。"""

    @pytest.mark.skipif(_FAST_BF is None, reason="需要 pycryptodome 才有两条路径")
    @pytest.mark.parametrize("size", [0, 1, 7, 8, 15, 16, 4095, 4096, 4097, 10_000])
    def test_numpy_matches_python(self, size, monkeypatch):
        data = bytes((i * 37 + 11) & 0xFF for i in range(size))

        fast = Blowfish(KEY).decipher_stream(data)

        monkeypatch.setattr(bf_mod, "_np", None)  # 强制纯 Python 回退
        slow = Blowfish(KEY).decipher_stream(data)

        assert fast == slow, f"size={size} 时两条路径结果不同"

    @pytest.mark.skipif(_FAST_BF is None, reason="需要 pycryptodome")
    def test_block_roundtrip(self):
        """encipher_block 与 decipher_block 互为逆运算。"""
        block = bytes(range(8))
        bf = Blowfish(KEY)
        assert bf.decipher_block(bf.encipher_block(block)) == block


class TestDecNameEquivalence:
    """预计算索引表必须与 bytes.find 结果完全一致。"""

    @pytest.mark.parametrize("raw", [
        b"xkv_TGR_001_001.tAz",
        b"AMA_ama_001_001.ogg",
        b"abc.DEF",
        bytes(range(32)),
        b"\x00\x01\x02" + b"A" * 29,
    ])
    def test_matches_reference_for_all_shifts(self, raw):
        for shift in range(52):
            assert _dec_name(raw, shift) == _reference_dec_name(raw, shift), (
                f"raw={raw!r} shift={shift} 结果不同"
            )

    def test_rev_index_table_is_consistent(self):
        """索引表必须与 _REV 双向一致。"""
        for i, b in enumerate(_REV):
            assert _REV_INDEX[b] == i


class TestBestNameEquivalence:
    """快速路径 + 剪枝的正确性。

    注意：这里**不要求**与暴力爆破完全一致——原实现对本来就可读的名字
    也会做一次逆变换，把 ``AMA_ama_001_001.ogg`` 变成 ``zmx_VIT_001_001.vCB``
    这类乱码。那是原实现的缺陷，快速路径修正了它。因此：
      - 混淆名（真实归档的常态）：两条路径必须一致
      - 明文名：快速路径应原样返回，并记录与旧行为的差异
    """

    @pytest.mark.parametrize("name", [
        "xkv_TGR_001_001.tAz",   # 真实归档里的混淆形态
        "NAL_jWh_001_002.JQP",
        "no_extension",
    ])
    def test_obfuscated_matches_bruteforce(self, name):
        raw = name.encode("latin-1")[:32]
        got, _ = _best_name(raw)
        want, _ = _reference_best_name(raw)
        assert got == want, f"{name!r}: 快速路径 {got!r} != 爆破 {want!r}"

    def test_plain_name_is_not_obfuscated(self):
        """明文名不应被逆变换成乱码（原实现的缺陷，本轮修正）。"""
        raw = b"AMA_ama_001_001.ogg"
        got, conf = _best_name(raw)
        assert got == "AMA_ama_001_001.ogg"
        assert conf == 1.0
        # 固化旧行为的差异，避免有人"修回去"
        assert _reference_best_name(raw)[0] != raw.decode("latin-1")

    def test_fast_path_returns_plain_known_extension(self):
        got, conf = _best_name(b"plain_name.ogg")
        assert got == "plain_name.ogg"
        assert conf == 1.0

    def test_unknown_extension_falls_back_to_bruteforce(self):
        """扩展名不在白名单时必须走爆破，不能被快速路径吞掉。"""
        raw = b"data.zzz"
        got, _ = _best_name(raw)
        want, _ = _reference_best_name(raw)
        assert got == want
