"""Blowfish（CatSystem2 使用的小端 u32 半字视图）。

与教科书 Blowfish 的唯一区别：8 字节块被解释为两个 little-endian u32
（而非大端半字）。密钥调度与标准算法一致。
"""

from __future__ import annotations

from .bf_tables import P_INIT, S_INIT

U32 = 0xFFFFFFFF

# 可选加速：pycryptodome 的 Blowfish ECB（标准大端半字视图）
try:
    from Crypto.Cipher import Blowfish as _PyCryptoBlowfish
    _FAST_BF = lambda key: _PyCryptoBlowfish.new(key, _PyCryptoBlowfish.MODE_ECB)
except ImportError:  # pragma: no cover - 环境未安装时走纯 Python
    _FAST_BF = None


def _f(s: tuple[int, ...], x: int) -> int:
    a = (x >> 24) & 0xFF
    b = (x >> 16) & 0xFF
    c = (x >> 8) & 0xFF
    d = x & 0xFF
    return ((s[a] + s[0x100 + b]) ^ s[0x200 + c]) + s[0x300 + d] & U32


class Blowfish:
    def __init__(self, key: bytes):
        if not key:
            raise ValueError("Blowfish key 不能为空")
        self.key = key
        self.p = list(P_INIT)
        self.s = list(S_INIT)
        j = 0
        for i in range(18):
            k = 0
            for _ in range(4):
                k = ((k << 8) | key[j % len(key)]) & U32
                j += 1
            self.p[i] ^= k
        l = r = 0
        for i in range(0, 18, 2):
            l, r = self._enc(l, r)
            self.p[i], self.p[i + 1] = l, r
        for box in range(4):
            for i in range(0, 256, 2):
                l, r = self._enc(l, r)
                self.s[box * 256 + i] = l
                self.s[box * 256 + i + 1] = r

    def _enc(self, l: int, r: int) -> tuple[int, int]:
        for i in range(16):
            l ^= self.p[i]
            r ^= _f(self.s, l)
            l, r = r, l
        l, r = r, l
        r ^= self.p[16]
        l ^= self.p[17]
        return l & U32, r & U32

    def _dec(self, l: int, r: int) -> tuple[int, int]:
        for i in range(17, 1, -1):
            l ^= self.p[i]
            r ^= _f(self.s, l)
            l, r = r, l
        l, r = r, l
        r ^= self.p[1]
        l ^= self.p[0]
        return l & U32, r & U32

    def decipher_u32(self, l: int, r: int) -> tuple[int, int]:
        return self._dec(l & U32, r & U32)

    def encipher_block(self, block: bytes) -> bytes:
        """加密 8 字节块（两个小端 u32）— decipher_block 的逆运算。"""
        if len(block) != 8:
            raise ValueError("Blowfish 块必须是 8 字节")
        l = int.from_bytes(block[:4], "little")
        r = int.from_bytes(block[4:], "little")
        l, r = self._enc(l, r)
        return l.to_bytes(4, "little") + r.to_bytes(4, "little")

    def decipher_block(self, block: bytes) -> bytes:
        """解密 8 字节块（两个小端 u32）。"""
        if len(block) != 8:
            raise ValueError("Blowfish 块必须是 8 字节")
        l = int.from_bytes(block[:4], "little")
        r = int.from_bytes(block[4:], "little")
        l, r = self._dec(l, r)
        return l.to_bytes(4, "little") + r.to_bytes(4, "little")

    def decipher_stream(self, data: bytes) -> bytes:
        # 优先用 pycryptodome 加速（大归档纯 Python 逐块太慢），
        # 未安装时回退到纯 Python 实现
        if _FAST_BF is not None:
            cipher = _FAST_BF(self.key)
            # 小端半字视图：每 4 字节半字反转后喂给标准 BF，再反转回来
            n = len(data) - (len(data) % 8)
            buf = bytearray(data[:n])
            b0, b1, b2, b3 = 0, 1, 2, 3
            for i in range(0, n, 8):
                buf[i:i+4] = bytes(reversed(buf[i:i+4]))
                buf[i+4:i+8] = bytes(reversed(buf[i+4:i+8]))
            dec = cipher.decrypt(bytes(buf))
            out = bytearray(dec)
            for i in range(0, n, 8):
                out[i:i+4] = bytes(reversed(out[i:i+4]))
                out[i+4:i+8] = bytes(reversed(out[i+4:i+8]))
            return bytes(out) + data[n:]

        n = len(data) - (len(data) % 8)
        out = bytearray()
        for i in range(0, n, 8):
            out += self.decipher_block(data[i:i + 8])
        out += data[n:]  # 尾部不足 8 字节原样保留
        return bytes(out)
