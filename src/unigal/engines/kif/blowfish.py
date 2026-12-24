"""Blowfish（CatSystem2 使用的小端 u32 半字视图）。

与教科书 Blowfish 的唯一区别：8 字节块被解释为两个 little-endian u32
（而非大端半字）。密钥调度与标准算法一致。
"""

from __future__ import annotations

from .bf_tables import P_INIT, S_INIT

U32 = 0xFFFFFFFF

# 可选加速：pycryptodome 的 Blowfish ECB（标准大端半字视图）
def _make_fast_bf(key: bytes):
    return _PyCryptoBlowfish.new(key, _PyCryptoBlowfish.MODE_ECB)


try:
    from Crypto.Cipher import Blowfish as _PyCryptoBlowfish
    _FAST_BF = _make_fast_bf
except ImportError:  # pragma: no cover - 环境未安装时走纯 Python
    _FAST_BF = None

# 可选加速：numpy 向量化半字字节反转（纯 Python 循环占解密耗时 72%）
try:
    import numpy as _np
except ImportError:  # pragma: no cover
    _np = None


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
        left = right = 0
        for i in range(0, 18, 2):
            left, right = self._enc(left, right)
            self.p[i], self.p[i + 1] = left, right
        for box in range(4):
            for i in range(0, 256, 2):
                left, right = self._enc(left, right)
                self.s[box * 256 + i] = left
                self.s[box * 256 + i + 1] = right

    def _enc(self, left: int, right: int) -> tuple[int, int]:
        for i in range(16):
            left ^= self.p[i]
            right ^= _f(self.s, left)
            left, right = right, left
        left, right = right, left
        right ^= self.p[16]
        left ^= self.p[17]
        return left & U32, right & U32

    def _dec(self, left: int, right: int) -> tuple[int, int]:
        for i in range(17, 1, -1):
            left ^= self.p[i]
            right ^= _f(self.s, left)
            left, right = right, left
        left, right = right, left
        right ^= self.p[1]
        left ^= self.p[0]
        return left & U32, right & U32

    def decipher_u32(self, left: int, right: int) -> tuple[int, int]:
        return self._dec(left & U32, right & U32)

    def encipher_block(self, block: bytes) -> bytes:
        """加密 8 字节块（两个小端 u32）— decipher_block 的逆运算。"""
        if len(block) != 8:
            raise ValueError("Blowfish 块必须是 8 字节")
        left = int.from_bytes(block[:4], "little")
        right = int.from_bytes(block[4:], "little")
        left, right = self._enc(left, right)
        return left.to_bytes(4, "little") + right.to_bytes(4, "little")

    def decipher_block(self, block: bytes) -> bytes:
        """解密 8 字节块（两个小端 u32）。"""
        if len(block) != 8:
            raise ValueError("Blowfish 块必须是 8 字节")
        left = int.from_bytes(block[:4], "little")
        right = int.from_bytes(block[4:], "little")
        left, right = self._dec(left, right)
        return left.to_bytes(4, "little") + right.to_bytes(4, "little")

    def decipher_stream(self, data: bytes) -> bytes:
        # 优先用 pycryptodome 加速（大归档纯 Python 逐块太慢），
        # 未安装时回退到纯 Python 实现
        if _FAST_BF is not None:
            cipher = _FAST_BF(self.key)
            # 小端半字视图：每 4 字节半字反转后喂给标准 BF，再反转回来。
            # 反转必须向量化——实测量级：Python 逐块循环 10MB 要 1.2s，
            # 占整个解密时间的 72%；numpy reshape 快约 130 倍。
            n = len(data) - (len(data) % 8)
            body = data[:n]
            if _np is not None and n >= 4096:
                arr = _np.frombuffer(body, dtype=_np.uint8).reshape(-1, 4)
                swapped = arr[:, ::-1].tobytes()
                dec = cipher.decrypt(swapped)
                arr2 = _np.frombuffer(dec, dtype=_np.uint8).reshape(-1, 4)
                return arr2[:, ::-1].tobytes() + data[n:]
            # 无 numpy：保持逐块回退（小数据量下开销可接受）
            buf = bytearray(body)
            for i in range(0, n, 8):
                buf[i:i + 4] = bytes(reversed(buf[i:i + 4]))
                buf[i+4:i+8] = bytes(reversed(buf[i+4:i+8]))
            dec = cipher.decrypt(bytes(buf))
            out = bytearray(dec)
            for i in range(0, n, 8):
                out[i:i + 4] = bytes(reversed(out[i:i + 4]))
                out[i+4:i+8] = bytes(reversed(out[i+4:i+8]))
            return bytes(out) + data[n:]

        n = len(data) - (len(data) % 8)
        out = bytearray()
        for i in range(0, n, 8):
            out += self.decipher_block(data[i:i + 8])
        out += data[n:]  # 尾部不足 8 字节原样保留
        return bytes(out)
