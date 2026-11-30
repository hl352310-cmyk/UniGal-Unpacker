"""Kirikiri Cxdec 解密算法（Steam 版加密）。

算法核心：
1. xcode 虚拟机：根据 seed 随机生成一段「伪 x86 指令序列」，解释执行
   得到一个 32 位结果。
2. 密钥块（EncryptionControlBlock）：1024 个 u32，游戏特定。
3. 解密：用文件名 hash 驱动 xcode 生成两个结果，推导出 3 个单字节
   密钥（key_8/key_9/key_10），对数据块做 XOR。

参考：
- KrkrExtract (xmoezzz/KrkrExtract) 的 Cxdec.cpp
- 游戏自带的 xp3filter.tjs

注意：x86 字节码语义是权威依据（源码注释部分有误）。已逐一核对：
  f7 d8 = NEG eax,  f7 d0 = NOT eax,  48 = DEC eax,  40 = INC eax,
  35 imm = XOR eax,imm,  05/2d imm = ADD/SUB eax,imm
"""

from __future__ import annotations

import re
import struct

# op 常量
OP_MOV_VAL = 0      # reg = imm
OP_MOV_REG = 1      # reg2 = reg
OP_NOT = 2          # reg = ~reg
OP_NEG = 3          # reg = -reg
OP_INC = 4          # reg += 1
OP_DEC = 5          # reg -= 1
OP_ADD_VAL = 6      # reg += imm
OP_SUB_VAL = 7      # reg -= imm
OP_XOR_VAL = 8      # reg ^= imm
OP_ADD_REG = 9      # reg += reg2
OP_SUB_REG = 10     # reg -= reg2
OP_PUSH = 11        # push reg2
OP_POP = 12         # reg2 = pop
OP_SHR_REG = 13     # reg >>= reg2 & 0xf
OP_SHL_REG = 14     # reg <<= reg2 & 0xf
OP_IMUL_REG = 15    # reg *= reg2
OP_LOAD_ARG = 16    # reg = arg
OP_INTERLACE = 79   # 位交织
OP_TABLE_ECB = 80   # reg = ecb[reg & 0x3ff]


class Cxdec:
    """Cxdec 解密器（xcode 虚拟机实现）。"""

    def __init__(self, ecb: list[int]):
        """ecb: 1024 个 u32 的密钥块。"""
        assert len(ecb) == 1024, "密钥块必须是 1024 个 u32"
        self.ecb = ecb
        self._xcode_seed = 0
        self._address_list: list[list | None] = [None] * 128

    # -- xcode 随机数 ------------------------------------------------

    def _xcode_rand(self) -> int:
        seed = self._xcode_seed
        self._xcode_seed = (1103515245 * seed + 12345) & 0xFFFFFFFF
        return (self._xcode_seed ^ (seed << 16) ^ (seed >> 16)) & 0xFFFFFFFF

    # -- xcode 解释执行 ----------------------------------------------

    def _execute(self, xcode: list, arg: int) -> int:
        reg = 0
        reg2 = 0
        stack: list[int] = []
        for inst in xcode:
            op = inst[0]
            if op == OP_MOV_VAL:
                reg = inst[1]
            elif op == OP_LOAD_ARG:
                reg = arg
            elif op == OP_MOV_REG:
                reg2 = reg
            elif op == OP_NOT:
                reg = (~reg) & 0xFFFFFFFF
            elif op == OP_NEG:
                reg = (-reg) & 0xFFFFFFFF
            elif op == OP_INC:
                reg = (reg + 1) & 0xFFFFFFFF
            elif op == OP_DEC:
                reg = (reg - 1) & 0xFFFFFFFF
            elif op == OP_ADD_VAL:
                reg = (reg + inst[1]) & 0xFFFFFFFF
            elif op == OP_SUB_VAL:
                reg = (reg - inst[1]) & 0xFFFFFFFF
            elif op == OP_XOR_VAL:
                reg ^= inst[1]
            elif op == OP_ADD_REG:
                reg = (reg + reg2) & 0xFFFFFFFF
            elif op == OP_SUB_REG:
                reg = (reg - reg2) & 0xFFFFFFFF
            elif op == OP_PUSH:
                stack.append(reg2)
            elif op == OP_POP:
                reg2 = stack.pop()
            elif op == OP_SHR_REG:
                reg >>= (reg2 & 0xF)
            elif op == OP_SHL_REG:
                reg = (reg << (reg2 & 0xF)) & 0xFFFFFFFF
            elif op == OP_IMUL_REG:
                reg = (reg * reg2) & 0xFFFFFFFF
            elif op == OP_TABLE_ECB:
                reg = self.ecb[reg & 0x3FF]
            elif op == OP_INTERLACE:
                reg = ((reg & 0xAAAAAAAA) >> 1) | ((reg & 0x55555555) << 1)
            else:
                raise ValueError(f"未知 op: {op}")
        return reg & 0xFFFFFFFF

    def _push(self, xcode: list, inst: list) -> bool:
        xcode.append(inst)
        return len(xcode) <= 128

    # -- xcode 构建（伪随机指令序列） ---------------------------------

    def _build_first_stage(self, xcode: list) -> bool:
        r = self._xcode_rand() % 3
        if r == 1:
            return self._push(xcode, [OP_MOV_VAL, self.ecb[self._xcode_rand() & 0x3FF]])
        if r == 0:
            return self._push(xcode, [OP_MOV_VAL, self._xcode_rand()])
        # r == 2: load arg
        return self._push(xcode, [OP_LOAD_ARG])

    def _build_stage0(self, xcode: list, stage: int) -> bool:
        if stage == 1:
            return self._build_first_stage(xcode)

        if self._xcode_rand() & 1:
            if not self._build_stage1(xcode, stage - 1):
                return False
        else:
            if not self._build_stage0(xcode, stage - 1):
                return False

        r = self._xcode_rand() & 7
        if r == 7:       # NEG EAX
            return self._push(xcode, [OP_NEG])
        if r == 3:       # ADD/SUB EAX, imm
            if self._xcode_rand() & 1:
                return self._push(xcode, [OP_ADD_VAL, self._xcode_rand()])
            return self._push(xcode, [OP_SUB_VAL, self._xcode_rand()])
        if r == 0:       # NOT EAX
            return self._push(xcode, [OP_NOT])
        if r == 6:       # XOR EAX, imm
            return self._push(xcode, [OP_XOR_VAL, self._xcode_rand()])
        if r == 4:       # table ECB
            return self._push(xcode, [OP_TABLE_ECB])
        if r == 5:       # interlace
            return self._push(xcode, [OP_INTERLACE])
        if r == 2:       # INC EAX
            return self._push(xcode, [OP_INC])
        # r == 1: DEC EAX
        return self._push(xcode, [OP_DEC])

    def _build_stage1(self, xcode: list, stage: int) -> bool:
        if stage == 1:
            return self._build_first_stage(xcode)

        if not self._push(xcode, [OP_PUSH]):
            return False
        if self._xcode_rand() & 1:
            if not self._build_stage1(xcode, stage - 1):
                return False
        else:
            if not self._build_stage0(xcode, stage - 1):
                return False

        if not self._push(xcode, [OP_MOV_REG]):
            return False

        if self._xcode_rand() & 1:
            if not self._build_stage1(xcode, stage - 1):
                return False
        else:
            if not self._build_stage0(xcode, stage - 1):
                return False

        r = self._xcode_rand() % 6
        if r == 2:       # SUB EAX, EBX
            ok = self._push(xcode, [OP_SUB_REG])
        elif r == 0:     # ADD EAX, EBX
            ok = self._push(xcode, [OP_ADD_REG])
        elif r == 1:     # SHR EAX, CL
            ok = self._push(xcode, [OP_SHR_REG])
        elif r == 4:     # SHL EAX, CL
            ok = self._push(xcode, [OP_SHL_REG])
        elif r == 5:     # IMUL EAX, EBX
            ok = self._push(xcode, [OP_IMUL_REG])
        else:            # r == 3: NEG EAX, ADD EAX, EBX
            ok = self._push(xcode, [OP_NEG]) and self._push(xcode, [OP_ADD_REG])
        if not ok:
            return False

        return self._push(xcode, [OP_POP])

    def _build(self, seed: int) -> list:
        self._xcode_seed = seed
        for stage in range(5, 0, -1):
            xcode: list = []
            if self._build_stage1(xcode, stage) and len(xcode) + 6 <= 128:
                return xcode
        raise ValueError("xcode 构建失败")

    # -- 解密 --------------------------------------------------------

    def _execute_xcode(self, hash_val: int) -> tuple[int, int]:
        index = hash_val & 0x7F
        hash_val >>= 7
        if self._address_list[index] is None:
            self._address_list[index] = self._build(index)
        xcode = self._address_list[index]
        r1 = self._execute(xcode, hash_val)
        r2 = self._execute(xcode, hash_val ^ 0xFFFFFFFF)
        return r1, r2

    def _decode_range(
        self, hash_val: int, offset: int, buf: bytearray, start: int, length: int
    ) -> None:
        """解密 buf[start:start+length]，offset 为该段在文件中的绝对偏移。"""
        r1, r2 = self._execute_xcode(hash_val)
        key_8 = (r1 >> 8) & 0xFF
        key_9 = (r1 >> 16) & 0xFF
        key_10 = r1 & 0xFF
        key1 = r2 >> 16
        key2 = r2 & 0xFFFF

        if key1 == key2:
            key2 += 1
        if not key_10:
            key_10 = 1

        # 两个「点」密钥，落在本段范围内则额外 XOR 对应位置
        if (key2 >= offset) and (key2 < offset + length):
            buf[start + (key2 - offset)] ^= key_9
        if (key1 >= offset) and (key1 < offset + length):
            buf[start + (key1 - offset)] ^= key_8

        # 全段统一 XOR key_10
        for i in range(start, start + length):
            buf[i] ^= key_10

    def decode(self, hash_val: int, offset: int, data: bytes) -> bytes:
        """解密一段数据。

        参数
        ----
        hash_val:
            文件名 hash（MurmurHash64B）。
        offset:
            数据在文件中的起始偏移。
        data:
            待解密数据（不可变），返回解密后的新 bytes。
        """
        buf = bytearray(data)
        boundary = (hash_val & 0x134) + 0x736
        length = len(data)

        # 前半段（offset 落在 boundary 之前的部分）
        dec_len = 0
        if offset < boundary:
            dec_len = min(length, boundary - offset)
            if dec_len > 0:
                self._decode_range(hash_val, offset, buf, 0, dec_len)
            remaining = length - dec_len
        else:
            remaining = length

        # 后半段（用变换后的 hash）
        if remaining > 0:
            self._decode_range(
                (hash_val >> 16) ^ hash_val,
                offset + dec_len,
                buf,
                dec_len,
                remaining,
            )

        return bytes(buf)


# -- 密钥块加载 ------------------------------------------------------

def load_encryption_control_block(tjs_path: str) -> list[int]:
    """从 xp3filter.tjs 提取 4096 字节密钥块，转为 1024 个 u32。"""
    with open(tjs_path, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    m = re.search(r"var tempBlock = \[(.*?)\];", txt, re.DOTALL)
    if not m:
        raise ValueError("未找到 tempBlock 数组")
    vals = re.findall(r"0x([0-9A-Fa-f]{2})", m.group(1))
    block = bytes(int(x, 16) for x in vals)
    if len(block) != 4096:
        raise ValueError(f"密钥块大小错误: {len(block)}（应为 4096）")
    return list(struct.unpack("<1024I", block))
