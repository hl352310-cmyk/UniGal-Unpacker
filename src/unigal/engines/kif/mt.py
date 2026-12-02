"""CatSystem2 使用的 MT19937（1998 原始 seeding 例程）。

不同于 Python random 的 init_genrand（2002），这里 seed 扩展用
`69069 * seed + 1` 的 LCG 变体。
"""

from __future__ import annotations

U32 = 0xFFFFFFFF
N, M = 624, 397
MATRIX_A = 0x9908B0DF
UPPER, LOWER = 0x80000000, 0x7FFFFFFF


class MT19937:
    def __init__(self, seed: int):
        seed &= U32
        self.mt = [0] * N
        for i in range(N):
            upper = seed & 0xFFFF0000
            seed = (69069 * seed + 1) & U32
            self.mt[i] = upper | ((seed & 0xFFFF0000) >> 16)
            seed = (69069 * seed + 1) & U32
        self.idx = N  # 首次调用时触发 twist

    def rand(self) -> int:
        if self.idx >= N:
            mt = self.mt
            for k in range(N - M):
                y = (mt[k] & UPPER) | (mt[k + 1] & LOWER)
                mt[k] = mt[k + M] ^ (y >> 1) ^ (MATRIX_A if y & 1 else 0)
            for k in range(N - M, N - 1):
                y = (mt[k] & UPPER) | (mt[k + 1] & LOWER)
                mt[k] = mt[k + M - N] ^ (y >> 1) ^ (MATRIX_A if y & 1 else 0)
            y = (mt[N - 1] & UPPER) | (mt[0] & LOWER)
            mt[N - 1] = mt[M - 1] ^ (y >> 1) ^ (MATRIX_A if y & 1 else 0)
            self.idx = 0
        y = self.mt[self.idx]
        self.idx += 1
        y ^= y >> 11
        y ^= ((y << 7) & U32) & 0x9D2C5680
        y ^= ((y << 15) & U32) & 0xEFC60000
        y ^= y >> 18
        return y & U32
