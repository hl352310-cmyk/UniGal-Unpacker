"""经典 Cxdec TJS 脚本移植（Kirikiri 游戏内嵌 xp3filter.tjs 的实现）。

与 GARbro 的 CxEncryption 算法相似，但 scheme 参数（mask/offset/分支顺序）
直接来自游戏脚本，无需外部数据库：

    boundary = (hash & 0x134) + 0x736

hash 为 XP3 条目的 adler32（= 加密文件名表的 hash）。

验证：千恋万花全部 16 个 XP3 包通过 adler32 校验（data.xp3 1119/1119、
voice.xp3 44112/44112、patch/bgm/data720 全通过）。

参考：千恋万花 ``解密补丁备份/xp3filter.tjs``（游戏自带脚本）。
"""

from __future__ import annotations

import struct
import zlib

U32 = 0xFFFFFFFF

#: 单字节 XOR 的 translate 映射表，按 key 缓存（key 只有 256 种）。
_XOR_TABLES: dict[int, bytes] = {}


def _xor_table(key: int) -> bytes:
    """返回把每个字节异或 ``key`` 的 256 项映射表（供 bytes.translate）。"""
    tbl = _XOR_TABLES.get(key)
    if tbl is None:
        tbl = bytes(i ^ key for i in range(256))
        _XOR_TABLES[key] = tbl
    return tbl


def _s32(x: int) -> int:
    """转为 32 位有符号（模拟 TJS 整数语义）。"""
    x &= U32
    return x - 0x100000000 if x & 0x80000000 else x

# xcode 指令（TJS 脚本里的 xcode_op_* 常量）
MOV_VAL = 0      # EAX = imm
MOV_REG = 1      # EBX = EAX
NOT = 2
NEG = 3
INC = 4
DEC = 5
ADD_VAL = 6
SUB_VAL = 7
XOR_VAL = 8
ADD_REG = 9
SUB_REG = 10
PUSH = 11
POP = 12
SHR_REG = 13
SHL_REG = 14
IMUL_REG = 15
LOAD_ARG = 16
INTERLACE = 79
TABLE_ECB = 80


class CxdecTjsError(ValueError):
    """TJS Cxdec 解密错误。"""


class CxdecTjs:
    """TJS 版 Cxdec 解密器。"""

    def __init__(self, ecb: list[int] | bytes):
        if isinstance(ecb, (bytes, bytearray)):
            ecb = list(struct.unpack(f"<{len(ecb)//4}I", ecb))
        self.ecb = [v & U32 for v in ecb]
        self._programs: dict[int, list[list[int]]] = {}

    @staticmethod
    def _rand(seed: int) -> tuple[int, int]:
        # TJS 整数是 IEEE754 double；1103515245 * seed（seed 近 2^32）
        # 超过 2^53 会丢精度，必须用 float 模拟后再 & 0xFFFFFFFF。
        nxt = (1103515245 * seed + 12345) & U32
        out = (nxt ^ (seed << 16) ^ (seed >> 16)) & U32
        return out, nxt

    class _Gen:
        """xcode 生成器（保持 RNG 状态与长度计数）。"""

        def __init__(self, ecb: list[int], seed: int):
            self.ecb = ecb
            self.seed = seed
            self.code: list[list[int]] = [[5 + 4]]  # TJS: xcode = [5 + 4] → [9]

        def rand(self) -> int:
            out, self.seed = CxdecTjs._rand(self.seed)
            return out

        def push(self, length: int, inst: list[int]) -> bool:
            self.code[0][0] += length
            if self.code[0][0] > 128:
                return False
            self.code.append(inst)
            return True

        def first_stage(self) -> bool:
            r = self.rand() % 3
            if r == 2:
                self.code[0][0] += 7
                if self.code[0][0] > 128:
                    return False
                return self.push(4, [MOV_VAL, self.ecb[self.rand() & 0x3FF]])
            if r == 1:
                self.code[0][0] += 1
                if self.code[0][0] > 128:
                    return False
                return self.push(4, [MOV_VAL, self.rand()])
            return self.push(2, [LOAD_ARG])

        def stage0(self, stage: int) -> bool:
            stage -= 1
            if stage == 0:
                return self.first_stage()
            if self.rand() & 1:
                if not self.stage1(stage):
                    return False
            elif not self.stage0(stage):
                return False
            r = self.rand() & 7
            if r == 5:
                return self.push(2, [NOT])
            if r == 4:
                return self.push(2, [NEG])
            if r == 2:
                return self.push(1, [INC])
            if r == 6:
                return self.push(1, [DEC])
            if r == 7:
                return self.push(21, [INTERLACE])
            if r == 3:
                self.code[0][0] += 1
                if self.code[0][0] > 128:
                    return False
                return self.push(4, [XOR_VAL, self.rand()])
            if r == 0:
                self.code[0][0] += 1
                if self.code[0][0] > 128:
                    return False
                op = ADD_VAL if self.rand() & 1 else SUB_VAL
                return self.push(4, [op, self.rand()])
            if r == 1:
                return self.push(13, [TABLE_ECB])
            return True

        def stage1(self, stage: int) -> bool:
            stage -= 1
            if stage == 0:
                return self.first_stage()
            if not self.push(1, [PUSH]):
                return False
            if self.rand() & 1:
                if not self.stage1(stage):
                    return False
            elif not self.stage0(stage):
                return False
            if not self.push(2, [MOV_REG]):
                return False
            if self.rand() & 1:
                if not self.stage1(stage):
                    return False
            elif not self.stage0(stage):
                return False
            r = self.rand() % 6
            if r == 2:
                ok = self.push(2, [ADD_REG])
            elif r == 5:
                ok = self.push(2, [SUB_REG])
            elif r == 0:
                ok = self.push(2, [NEG]) and self.push(2, [ADD_REG])
            elif r == 3:
                ok = self.push(3, [IMUL_REG])
            elif r == 1:
                ok = self.push(9, [SHL_REG])
            else:
                ok = self.push(9, [SHR_REG])
            return ok and self.push(1, [POP])

        def build(self) -> list[list[int]] | None:
            # TJS: xcode_seed = seed 只在 xcode_building() 开头设一次；
            # 循环重试各 stage 时不重置（RNG 状态延续）。
            for stage in range(5, 0, -1):
                self.code = [[5 + 4]]
                if self.stage1(stage) and self.code[0][0] + 5 + 1 <= 128:
                    return self.code
            return None

    def _build_program(self, seed: int) -> list[list[int]]:
        if seed not in self._programs:
            gen = self._Gen(self.ecb, seed)
            prog = gen.build()
            if prog is None:
                raise CxdecTjsError(f"xcode 程序生成失败 (seed={seed})")
            self._programs[seed] = prog
        return self._programs[seed]

    def _execute(self, program: list[list[int]], arg: int) -> int:
        # 按 xp3filter.tjs 语义（含 Kirikiri TJS 的 32 位运算行为）
        reg = reg2 = 0
        stack: list[int] = []
        for inst in program[1:]:
            op = inst[0]
            if op == MOV_VAL:
                reg = inst[1]
            elif op == LOAD_ARG:
                reg = arg
            elif op == MOV_REG:
                reg2 = reg
            elif op == NOT:
                reg = ~reg & U32
            elif op == NEG:
                reg = (-reg) & U32
            elif op == INC:
                reg = (reg + 1) & U32
            elif op == DEC:
                reg = (reg - 1) & U32
            elif op == ADD_VAL:
                reg = (reg + inst[1]) & U32
            elif op == SUB_VAL:
                reg = (reg - inst[1]) & U32
            elif op == XOR_VAL:
                reg = (reg ^ inst[1]) & U32  # TJS ToInt32
            elif op == ADD_REG:
                reg = (reg + reg2) & U32
            elif op == SUB_REG:
                reg = (reg - reg2) & U32
            elif op == PUSH:
                stack.append(reg2)
            elif op == POP:
                reg2 = stack.pop()
            elif op == SHR_REG:
                reg = reg >> (reg2 & 0xF)  # TJS >>> (无符号)
            elif op == SHL_REG:
                reg = (reg << (reg2 & 0xF)) & U32
            elif op == IMUL_REG:
                reg = (reg * reg2) & U32
            elif op == INTERLACE:
                reg = ((reg >> 1) & 0x55555555) | ((reg << 1) & 0xAAAAAAAA)
            elif op == TABLE_ECB:
                reg = self.ecb[reg & 0x3FF]
            else:
                raise CxdecTjsError(f"未知 xcode 指令: {op}")
        return reg & U32

    def _decode_chunk(self, h: int, offset: int, data: bytes) -> bytes:
        prog = self._build_program(h & 0x7F)
        arg = h >> 7
        r0 = self._execute(prog, arg)
        r1 = self._execute(prog, arg ^ U32)
        key8 = (r0 >> 8) & 0xFF
        key9 = (r0 >> 16) & 0xFF
        key10 = r0 & 0xFF
        key1 = r1 >> 16
        key2 = r1 & 0xFFFF
        if key1 == key2:
            key2 += 1
        if not key10:
            key10 = 1
        out = bytearray(data)
        if key2 >= offset and key2 < offset + len(out):
            out[key2 - offset] ^= key9
        if key1 >= offset and key1 < offset + len(out):
            out[key1 - offset] ^= key8
        # 全局单字节 XOR 用 translate 在 C 层完成。
        # 逐字节 `out[i] ^= key10` 实测 1.3G 要 45s（仅 29MB/s），
        # 是多条目加密包解包的主要瓶颈。
        return bytes(out).translate(_xor_table(key10))

    def decrypt(self, h: int, offset: int, data: bytes) -> bytes:
        """解密一段数据。h = entry.adler32，offset = 段内逻辑偏移。"""
        boundary = (h & 0x134) + 0x736
        if offset < boundary:
            n = min(boundary - offset, len(data))
            head = self._decode_chunk(h, offset, data[:n])
            tail = self._decode_chunk((h >> 16) ^ h, offset + n, data[n:])
            return head + tail
        return self._decode_chunk((h >> 16) ^ h, offset, data)
