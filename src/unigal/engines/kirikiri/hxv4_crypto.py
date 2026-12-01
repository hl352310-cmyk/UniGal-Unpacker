"""HXV4 解密核心：DripValue VM + filter state + Hxv4 表解析。

算法移植自 ``hktkqj/cxdec-hxv4-static-analysis``（研究工具，MIT/公开），
经 Sanoba Witch 真实样本逐字节验证。需要 PyCryptodome 做
XChaCha20-Poly1305（仅 Hxv4 表解密用到；filter 解密本身纯标准库）。

数据流：
    drip_program.json → DripProgram（128 条 lane 的 VM）
    XP3 Hxv4 chunk → XChaCha20-Poly1305 → zlib → TJS Variant → entry keys
    entry key + open_flag → DripProgram.build_filter_state() → 48B seed
    seed → FilterRuntimeState → 按逻辑 offset 对文件内容 XOR
"""

from __future__ import annotations

import json
import struct
import zlib
from dataclasses import dataclass

U32 = 0xFFFFFFFF
U64 = 0xFFFFFFFFFFFFFFFF

# Hxv4 表解密默认密钥（drip_program.json 里若有则优先用里面的）
HXV4_KEY = bytes.fromhex(
    "e4dc1d99d9d9fb1ae5f7529ee70f841b"
    "fadb13d12f4d22b99170d6cc6a62bc54"
)
HXV4_NONCES = {
    0: bytes.fromhex(
        "d99230e02623f4a0c4f2857682b4de6d"
        "fefe820b57060e50b7cc2580db04d993"
    )[:24],
    1: bytes.fromhex(
        "b96f89630850dd23a13810c7718ad003"
        "936d1d4a3ae008909be93eee7ac8fc3e"
    )[:24],
}

# DripValue VM opcodes（callback RVA）
OP_ADD_IMM = 0x17C50
OP_RECURSE = 0x17C60
OP_ADD_SCRATCH = 0x17CB0
OP_MUL_SCRATCH = 0x17CD0
OP_SCRATCH_MINUS_RESULT = 0x17CF0
OP_SHL_SCRATCH = 0x17D10
OP_SHR_SCRATCH = 0x17D30
OP_SUB_SCRATCH = 0x17D50
OP_BIT_SHUFFLE = 0x17D70
OP_SET_IMM = 0x17DA0
OP_SET_SEED = 0x17DB0
OP_DEC = 0x17DD0
OP_INC = 0x17DE0
OP_NEG = 0x17DF0
OP_NOT = 0x17E00
OP_TABLE_IMM = 0x17E10
OP_TABLE_MASKED = 0x17E30
OP_SUB_IMM = 0x17E50
OP_STORE_SCRATCH = 0x17E60
OP_XOR_IMM = 0x17E80
OP_STOP = 0x51D90


class Hxv4Error(ValueError):
    """HXV4 解密错误。"""


@dataclass
class _EvalState:
    seed: int
    scratch: int = 0


class DripProgram:
    """DripValueImpl 的解释器：128 条 lane，每条是一串 (param, op)。"""

    def __init__(
        self,
        *,
        holder_words: list[int],
        context_u32: list[int],
        lanes: list[list[tuple[int, int]]],
        hxv4_key: bytes | None = None,
        hxv4_nonces: dict[int, bytes] | None = None,
    ):
        if len(lanes) != 128:
            raise Hxv4Error(f"drip program 必须含 128 条 lane，实际 {len(lanes)}")
        if len(holder_words) < 6:
            raise Hxv4Error("drip program holder_words 不完整")
        self.holder_words = tuple(v & U32 for v in holder_words)
        self.context_u32 = tuple(v & U32 for v in context_u32)
        self.lanes = tuple(tuple((p & U32, op) for p, op in lane) for lane in lanes)
        self.hxv4_key = hxv4_key
        self.hxv4_nonces = hxv4_nonces or {}

    @classmethod
    def load(cls, path) -> "DripProgram":
        """从 drip_program.json 加载。"""
        from pathlib import Path

        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        lanes_blob = payload.get("lanes")
        if not isinstance(lanes_blob, list):
            raise Hxv4Error("drip_program.json 缺少 lanes")
        lanes: list[list[tuple[int, int]]] = []
        for lane in lanes_blob:
            records = lane.get("records") if isinstance(lane, dict) else None
            if not isinstance(records, list):
                raise Hxv4Error("drip lane 缺少 records")
            lanes.append([(int(r[0]), int(r[1])) for r in records])
        nonces = None
        if payload.get("hxv4_nonce0") and payload.get("hxv4_nonce1"):
            nonces = {
                0: bytes.fromhex(payload["hxv4_nonce0"]),
                1: bytes.fromhex(payload["hxv4_nonce1"]),
            }
        return cls(
            holder_words=[int(v) for v in payload["holder_words"]],
            context_u32=[int(v) for v in payload["context_u32"]],
            lanes=lanes,
            hxv4_key=bytes.fromhex(payload["hxv4_key"]) if payload.get("hxv4_key") else None,
            hxv4_nonces=nonces,
        )

    def _context(self, index: int) -> int:
        if not 0 <= index < len(self.context_u32):
            raise Hxv4Error(f"context 索引越界: {index:#x}")
        return self.context_u32[index]

    def _eval(self, records, pc: int, result: int, state: _EvalState):
        result &= U32
        scratch = state.scratch & U32
        seed = state.seed & U32
        while pc < len(records):
            param, op = records[pc]
            pc += 1
            if op == OP_STOP:
                break
            if op == OP_RECURSE:
                nested = _EvalState(seed=seed, scratch=scratch)
                result, pc, _ = self._eval(records, pc, result, nested)
                continue
            if op == OP_ADD_IMM:
                result += param
            elif op == OP_ADD_SCRATCH:
                result += scratch
            elif op == OP_MUL_SCRATCH:
                result *= scratch
            elif op == OP_SCRATCH_MINUS_RESULT:
                result = scratch - result
            elif op == OP_SHL_SCRATCH:
                result <<= scratch & 0xF
            elif op == OP_SHR_SCRATCH:
                result = (result & U32) >> (scratch & 0xF)
            elif op == OP_SUB_SCRATCH:
                result -= scratch
            elif op == OP_BIT_SHUFFLE:
                result = (2 * (result & (~param & U32))) | ((param >> 1) & (result >> 1))
            elif op == OP_SET_IMM:
                result = param
            elif op == OP_SET_SEED:
                result = seed
            elif op == OP_DEC:
                result -= 1
            elif op == OP_INC:
                result += 1
            elif op == OP_NEG:
                result = -result
            elif op == OP_NOT:
                result = ~result
            elif op == OP_TABLE_IMM:
                result = self._context(param)
            elif op == OP_TABLE_MASKED:
                result = self._context(param & result)
            elif op == OP_SUB_IMM:
                result -= param
            elif op == OP_STORE_SCRATCH:
                scratch = result & U32
                result = scratch
            elif op == OP_XOR_IMM:
                result = (result & U32) ^ param
            else:
                raise Hxv4Error(f"未知 Drip op RVA: 0x{op:x}")
            result &= U32
        return result, pc, _EvalState(seed=seed, scratch=scratch)

    def eval_lane(self, lane_index: int, seed: int) -> int:
        if not 0 <= lane_index < len(self.lanes):
            raise Hxv4Error(f"lane 越界: {lane_index}")
        result, _, _ = self._eval(self.lanes[lane_index], 0, 0, _EvalState(seed=seed & U32))
        return result

    def get64(self, value: int) -> int:
        value &= U32
        lane = value & 0x7F
        seed = value >> 7
        lo = self.eval_lane(lane, seed)
        hi = self.eval_lane(lane, ~seed & U32)
        return (lo | (hi << 32)) & U64

    def build_filter_state(self, key: int, open_flag: int) -> bytes:
        """由 entry key + open flag 派生 48 字节 filter seed state。"""
        key &= U64
        lo, hi = key & U32, key >> 32
        if not (open_flag & 1):
            lo ^= self.holder_words[2]
            hi ^= self.holder_words[3]
        key64 = lo | (hi << 32)

        state = bytearray(48)
        struct.pack_into("<Q", state, 0, self.get64(lo))
        struct.pack_into("<Q", state, 8, self.get64(hi))
        bulk_offset = self.holder_words[5] + (self.holder_words[4] & (key64 >> 16))
        struct.pack_into("<I", state, 16, bulk_offset & U32)
        struct.pack_into("<I", state, 20, 0)

        cur = (~key64) & U64
        bitpos = -1
        out = 24
        while out < 40:
            if bitpos < 0:
                cur = (~self.get64(cur & U32)) & U64
                bitpos = 64
            else:
                state[out] = (cur >> bitpos) & 0xFF
                out += 1
            bitpos -= 8
        state[44] = 1
        state[45] = 0
        return bytes(state)


@dataclass(frozen=True)
class _Boundary:
    pos0: int
    pos1: int
    key: int
    byte0: int
    byte1: int


class FilterRuntimeState:
    """FilterImpl_InitState + FilterImpl_Apply 的等价实现。"""

    def __init__(self, seed_state: bytes):
        if len(seed_state) != 48:
            raise Hxv4Error(f"filter seed 必须 48 字节，实际 {len(seed_state)}")
        null_mode = bool(seed_state[45])
        self.boundary0 = self._init_boundary(struct.unpack_from("<Q", seed_state, 0)[0], null_mode)
        self.boundary1 = self._init_boundary(struct.unpack_from("<Q", seed_state, 8)[0], null_mode)
        self.split_offset = struct.unpack_from("<Q", seed_state, 16)[0]
        self.bulk_key = seed_state[24:40] if seed_state[44] else b""

    @staticmethod
    def _init_boundary(value: int, null_mode: bool) -> _Boundary:
        pos0 = (value >> 48) & 0xFFFF
        pos1 = (value >> 32) & 0xFFFF
        if pos0 == pos1:
            pos1 += 1
        key_byte = value & 0xFF
        byte0 = (value >> 8) & 0xFF
        byte1 = (value >> 16) & 0xFF
        if key_byte == 0:
            key_byte = 0 if null_mode else 0xA5
        key = (key_byte * 0x01010101) & U32
        if null_mode:
            byte0 = byte1 = 0
        return _Boundary(pos0, pos1, key, byte0, byte1)

    @staticmethod
    def _xor_rotated(data: bytearray, *, logical: int, buf: int, size: int, key: int):
        for i in range(size):
            shift = ((logical + i) & 3) * 8
            data[buf + i] ^= (key >> shift) & 0xFF

    @staticmethod
    def _xor_byte(data: bytearray, *, chunk_start: int, buf: int, size: int, pos: int, val: int):
        if val and chunk_start <= pos < chunk_start + size:
            data[buf + pos - chunk_start] ^= val

    def _apply_boundary(self, data: bytearray, b: _Boundary, *, chunk_start: int, buf: int, size: int):
        if size <= 0:
            return
        self._xor_rotated(data, logical=chunk_start, buf=buf, size=size, key=b.key)
        self._xor_byte(data, chunk_start=chunk_start, buf=buf, size=size, pos=b.pos0, val=b.byte0)
        self._xor_byte(data, chunk_start=chunk_start, buf=buf, size=size, pos=b.pos1, val=b.byte1)

    def apply(self, data: bytearray, offset: int) -> None:
        """就地解密一段数据；offset 是文件内的逻辑偏移。"""
        if not data:
            return
        size = len(data)
        end = offset + size
        if self.bulk_key and offset < len(self.bulk_key):
            for logical in range(max(offset, 0), min(end, len(self.bulk_key))):
                data[logical - offset] ^= self.bulk_key[logical]
        split = self.split_offset
        if split <= offset:
            self._apply_boundary(data, self.boundary1, chunk_start=offset, buf=0, size=size)
        elif split < end:
            first = split - offset
            self._apply_boundary(data, self.boundary0, chunk_start=offset, buf=0, size=first)
            self._apply_boundary(data, self.boundary1, chunk_start=split, buf=first, size=end - split)
        else:
            self._apply_boundary(data, self.boundary0, chunk_start=offset, buf=0, size=size)


# ---- Hxv4 表解析 ------------------------------------------------------


class _TjsReader:
    """读取大端 TJS Variant blob。"""

    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def read(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise Hxv4Error("TJS 数据被截断")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def u8(self) -> int:
        return self.read(1)[0]

    def i32(self) -> int:
        return struct.unpack(">i", self.read(4))[0]

    def i64(self) -> int:
        return struct.unpack(">q", self.read(8))[0]

    def f64(self) -> float:
        return struct.unpack(">d", self.read(8))[0]

    def string(self) -> str:
        n = self.i32()
        if n < 0:
            raise Hxv4Error("TJS 字符串长度为负")
        return self.read(n * 2).decode("utf-16-be", errors="replace")

    def value(self):
        tag = self.u8()
        signed = tag if tag < 0x80 else tag - 0x100
        if signed in (0, 1):
            return None
        if signed == 2:
            return self.string()
        if signed == 3:
            n = self.i32()
            if n < 0:
                raise Hxv4Error("TJS octet 长度为负")
            return self.read(n)
        if signed == 4:
            return self.i64()
        if signed == 5:
            return self.f64()
        if signed == -127:  # 0x81: array
            n = self.i32()
            if n < 0:
                raise Hxv4Error("TJS 数组长度为负")
            return [self.value() for _ in range(n)]
        if signed == -63:   # 0xC1: dictionary
            n = self.i32()
            if n < 0:
                raise Hxv4Error("TJS 字典长度为负")
            return {self.string(): self.value() for _ in range(n)}
        raise Hxv4Error(f"未知 TJS Variant tag: 0x{tag:02x}")


def decrypt_hxv4_payload(payload: bytes, flags: int, program: DripProgram) -> bytes:
    """XChaCha20-Poly1305 解密 Hxv4 表 payload。"""
    try:
        from Crypto.Cipher import ChaCha20_Poly1305
    except ImportError as exc:
        raise Hxv4Error("HXV4 表解密需要 PyCryptodome（pip install pycryptodome）") from exc
    if len(payload) < 21:
        raise Hxv4Error("Hxv4 payload 太短")
    key = program.hxv4_key or HXV4_KEY
    nonces = program.hxv4_nonces or HXV4_NONCES
    cipher = ChaCha20_Poly1305.new(key=key, nonce=nonces[flags & 1])
    return cipher.decrypt_and_verify(payload[16:], payload[:16])


def parse_hxv4_table(
    archive: bytes,
    descriptor_offset: int,
    descriptor_size: int,
    descriptor_flags: int,
    entry_names: list[str],
    program: DripProgram,
) -> dict[int, int]:
    """解析 Hxv4 表，返回 ``{xp3 条目索引: entry key}``。"""
    payload = archive[descriptor_offset:descriptor_offset + descriptor_size]
    plain = decrypt_hxv4_payload(payload, descriptor_flags, program)
    if len(plain) < 4:
        raise Hxv4Error("Hxv4 表解密结果太短")
    expected = struct.unpack_from("<I", plain, 0)[0]
    blob = zlib.decompress(plain[4:])
    if len(blob) != expected:
        raise Hxv4Error(f"Hxv4 表大小不符: {len(blob)} != {expected}")

    value = _TjsReader(blob).value()
    if not isinstance(value, list) or len(value) % 2:
        raise Hxv4Error("Hxv4 表结构异常")
    # 外部工具判据：仅当第 2 个条目名为 startup.tjs 时才偏移 1
    entry_base = 1 if len(entry_names) > 1 and entry_names[1] == "startup.tjs" else 0
    entry_count = len(entry_names)
    out: dict[int, int] = {}
    for gi in range(0, len(value), 2):
        group = value[gi + 1]
        if not isinstance(group, list) or len(group) % 2:
            raise Hxv4Error("Hxv4 group 结构异常")
        for ii in range(0, len(group), 2):
            pair = group[ii + 1]
            if (
                not isinstance(pair, list)
                or len(pair) != 2
                or not isinstance(pair[0], int)
                or not isinstance(pair[1], int)
            ):
                raise Hxv4Error("Hxv4 record 结构异常")
            packed = pair[0]
            archive_slot = (packed >> 16) & 0xFFFF
            filter_flag = packed & 0xFFFF
            if archive_slot != 0:
                continue
            idx = filter_flag + entry_base
            if 0 <= idx < entry_count:
                out[idx] = pair[1]
    return out


def build_filter_states(
    archive: bytes,
    entries,
    *,
    descriptor_offset: int,
    descriptor_size: int,
    descriptor_flags: int,
    program: DripProgram,
    open_flag: int | None = None,
) -> dict[int, FilterRuntimeState]:
    """为所有 XP3 条目构建 filter state。"""
    names = [getattr(e, "name", "") for e in entries]
    keys = parse_hxv4_table(
        archive, descriptor_offset, descriptor_size, descriptor_flags,
        names, program,
    )
    flag = descriptor_flags & 1 if open_flag is None else open_flag
    return {
        idx: FilterRuntimeState(program.build_filter_state(key, flag))
        for idx, key in keys.items()
    }
