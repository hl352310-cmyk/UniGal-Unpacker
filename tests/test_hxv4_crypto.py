"""HXV4 解密核心测试（DripValue VM + filter state + Hxv4 表解析）。

覆盖策略：
- ``drip_program_test.json`` 里的 lane 全是 STOP，只能验证「不动」的路径，
  所以 VM 的每条 opcode 用**手工构造的 lane** 单独打靶，断言的是语义值
  （不是「跑通即可」）；
- filter state / TJS 解析 / 表解析全部用合成字节，不依赖真实游戏样本；
- XChaCha20-Poly1305 需要 PyCryptodome（非项目依赖），用
  ``pytest.importorskip`` 做软依赖：装了就跑真实加解密往返，
  没装则跳过 —— 绝不能让 CI 因为缺包变红。
"""

from __future__ import annotations

import json
import struct
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from unigal.engines.kirikiri import hxv4_crypto as hc

DATA = Path(__file__).parent / "data"


@pytest.fixture
def program():
    return hc.DripProgram.load(DATA / "drip_program_test.json")


# --------------------------------------------------------------------------
# 构造工具
# --------------------------------------------------------------------------
def make_program(lane0, *, context=None, holder=None) -> hc.DripProgram:
    """构造只让 lane 0 有内容的程序；其余 127 条为空（立即结束）。"""
    lanes = [list(lane0)] + [[] for _ in range(127)]
    return hc.DripProgram(
        holder_words=list(holder or [0] * 6),
        context_u32=list(context or [0] * 16),
        lanes=lanes,
    )


def make_sensitive_program(*, holder=None, context=None, key=None) -> hc.DripProgram:
    """128 条 lane 全部 ``SET_SEED``。

    测试素材里的 lane 全是 STOP，``get64`` 恒为 0，任何输入都得到同一个
    filter state —— 那样断言不出「key 变了 state 也该变」。这里换成
    恒等 lane，让派生结果真正依赖输入。
    """
    lanes = [[(0, hc.OP_SET_SEED), (0, hc.OP_STOP)] for _ in range(128)]
    return hc.DripProgram(
        holder_words=list(holder or [0] * 6),
        context_u32=list(context or [0] * 16),
        lanes=lanes,
        hxv4_key=key,
    )


def tjs_int(n: int) -> bytes:
    return bytes([0x04]) + struct.pack(">q", n)


def tjs_str(s: str) -> bytes:
    return bytes([0x02]) + struct.pack(">i", len(s)) + s.encode("utf-16-be")


def _tjs_dict_key(s: str) -> bytes:
    """字典的 key 是**裸**长度前缀字符串（没有 0x02 tag）。"""
    return struct.pack(">i", len(s)) + s.encode("utf-16-be")


def tjs(value) -> bytes:
    """把 Python 值编码成 TJS Variant（``_TjsReader`` 的逆向）。"""
    if value is None:
        return b"\x00"
    if isinstance(value, str):
        return tjs_str(value)
    if isinstance(value, bytes):
        return bytes([0x03]) + struct.pack(">i", len(value)) + value
    if isinstance(value, float):
        return bytes([0x05]) + struct.pack(">d", value)
    if isinstance(value, int):
        return tjs_int(value)
    if isinstance(value, list):
        return bytes([0x81]) + struct.pack(">i", len(value)) + b"".join(
            tjs(v) for v in value
        )
    if isinstance(value, dict):
        body = b"".join(_tjs_dict_key(k) + tjs(v) for k, v in value.items())
        return bytes([0xC1]) + struct.pack(">i", len(value)) + body
    raise TypeError(f"不支持的类型: {type(value)!r}")


def hxv4_plain(table_value) -> bytes:
    """把表内容打成「u32 解压后长度 + zlib(TJS)」明文。"""
    blob = tjs(table_value)
    return struct.pack("<I", len(blob)) + zlib.compress(blob)


def make_seed(
    *,
    boundary0: int = 0,
    boundary1: int = 0,
    split: int = 0,
    bulk: bytes = b"",
    bulk_active: bool = False,
    null_mode: bool = False,
) -> bytes:
    """直接拼 48 字节 filter seed（等价于 ``build_filter_state`` 的产物）。"""
    state = bytearray(48)
    struct.pack_into("<Q", state, 0, boundary0)
    struct.pack_into("<Q", state, 8, boundary1)
    struct.pack_into("<Q", state, 16, split)
    if bulk:
        state[24:24 + len(bulk[:16])] = bulk[:16]
    state[44] = 1 if bulk_active else 0
    state[45] = 1 if null_mode else 0
    return bytes(state)


def boundary_value(pos0: int, pos1: int, key_byte: int, byte0: int, byte1: int) -> int:
    """按 ``_init_boundary`` 的位布局反推 u64。"""
    return (
        ((pos0 & 0xFFFF) << 48)
        | ((pos1 & 0xFFFF) << 32)
        | ((byte1 & 0xFF) << 16)
        | ((byte0 & 0xFF) << 8)
        | (key_byte & 0xFF)
    )


class TestDripProgram:
    def test_load(self, program):
        assert len(program.lanes) == 128
        assert len(program.holder_words) == 6

    def test_get64(self, program):
        # 测试 lane 全部是 STOP，结果恒为 0
        assert program.get64(0) == 0
        assert program.get64(0xFFFFFFFF) == 0

    def test_build_filter_state(self, program):
        state = program.build_filter_state(0x12345678, 1)
        assert len(state) == 48
        assert state[44] == 1  # bulk key 存在
        assert state[45] == 0  # 非 null 模式

    def test_open_flag_0_xors_holder(self, program):
        s1 = program.build_filter_state(0x12345678, 1)
        s2 = program.build_filter_state(0x12345678, 0)
        # holder_words 全 0，所以两种 flag 结果应相同
        assert s1 == s2

    def test_rejects_bad_lane_count(self):
        with pytest.raises(hc.Hxv4Error, match="128"):
            hc.DripProgram(holder_words=[0] * 6, context_u32=[], lanes=[])

    def test_rejects_short_holder_words(self):
        with pytest.raises(hc.Hxv4Error, match="holder_words"):
            hc.DripProgram(holder_words=[0] * 5, context_u32=[], lanes=[[]] * 128)

    def test_open_flag_0_really_xors_holder(self):
        """holder_words 非 0 时，open_flag 的奇偶必须改变派生结果。"""
        prog = make_sensitive_program(holder=[1, 2, 0x1000, 0x2000, 5, 6])
        assert prog.build_filter_state(0x1234, 1) != prog.build_filter_state(0x1234, 0)


class TestDripProgramLoad:
    def test_missing_lanes(self, tmp_path: Path):
        p = tmp_path / "bad.json"
        p.write_text(json.dumps({"holder_words": [0] * 6, "context_u32": []}),
                     encoding="utf-8")
        with pytest.raises(hc.Hxv4Error, match="lanes"):
            hc.DripProgram.load(p)

    def test_lane_without_records(self, tmp_path: Path):
        p = tmp_path / "bad.json"
        p.write_text(
            json.dumps({"holder_words": [0] * 6, "context_u32": [],
                        "lanes": [{"records": None}]}),
            encoding="utf-8",
        )
        with pytest.raises(hc.Hxv4Error, match="records"):
            hc.DripProgram.load(p)

    def test_nonces_and_key_roundtrip(self, tmp_path: Path):
        payload = {
            "holder_words": [0] * 6,
            "context_u32": [0] * 4,
            "lanes": [{"records": [[0, hc.OP_STOP]]} for _ in range(128)],
            "hxv4_key": "11" * 32,
            "hxv4_nonce0": "22" * 24,
            "hxv4_nonce1": "33" * 24,
        }
        p = tmp_path / "ok.json"
        p.write_text(json.dumps(payload), encoding="utf-8")
        prog = hc.DripProgram.load(p)
        assert prog.hxv4_key == b"\x11" * 32
        assert prog.hxv4_nonces[0] == b"\x22" * 24
        assert prog.hxv4_nonces[1] == b"\x33" * 24


class TestDripVmOpcodes:
    """每条 opcode 一个用例，断言真实数值语义。"""

    def test_add_imm(self):
        prog = make_program([(5, hc.OP_ADD_IMM), (0, hc.OP_STOP)])
        assert prog.eval_lane(0, 0) == 5

    def test_sub_imm(self):
        prog = make_program(
            [(5, hc.OP_ADD_IMM), (3, hc.OP_SUB_IMM), (0, hc.OP_STOP)]
        )
        assert prog.eval_lane(0, 0) == 2

    def test_xor_imm(self):
        prog = make_program(
            [(0b1010, hc.OP_SET_IMM), (0b0110, hc.OP_XOR_IMM), (0, hc.OP_STOP)]
        )
        assert prog.eval_lane(0, 0) == 0b1100

    def test_set_imm(self):
        prog = make_program([(0x1234, hc.OP_SET_IMM), (0, hc.OP_STOP)])
        assert prog.eval_lane(0, 0) == 0x1234

    def test_set_seed(self):
        prog = make_program([(0, hc.OP_SET_SEED), (0, hc.OP_STOP)])
        assert prog.eval_lane(0, 0x99) == 0x99

    def test_dec(self):
        prog = make_program(
            [(1, hc.OP_SET_IMM), (0, hc.OP_DEC), (0, hc.OP_STOP)]
        )
        assert prog.eval_lane(0, 0) == 0

    def test_inc_wraps_at_u32(self):
        prog = make_program(
            [(0xFFFFFFFF, hc.OP_SET_IMM), (0, hc.OP_INC), (0, hc.OP_STOP)]
        )
        assert prog.eval_lane(0, 0) == 0

    def test_neg_is_two_complement(self):
        prog = make_program(
            [(1, hc.OP_SET_IMM), (0, hc.OP_NEG), (0, hc.OP_STOP)]
        )
        assert prog.eval_lane(0, 0) == 0xFFFFFFFF

    def test_not(self):
        prog = make_program(
            [(0x0F0F, hc.OP_SET_IMM), (0, hc.OP_NOT), (0, hc.OP_STOP)]
        )
        assert prog.eval_lane(0, 0) == 0xFFFFF0F0

    def test_store_and_add_scratch(self):
        prog = make_program([
            (10, hc.OP_ADD_IMM),
            (0, hc.OP_STORE_SCRATCH),
            (7, hc.OP_SET_IMM),
            (0, hc.OP_ADD_SCRATCH),
            (0, hc.OP_STOP),
        ])
        assert prog.eval_lane(0, 0) == 17

    def test_mul_scratch(self):
        prog = make_program([
            (10, hc.OP_ADD_IMM),
            (0, hc.OP_STORE_SCRATCH),
            (7, hc.OP_SET_IMM),
            (0, hc.OP_MUL_SCRATCH),
            (0, hc.OP_STOP),
        ])
        assert prog.eval_lane(0, 0) == 70

    def test_scratch_minus_result(self):
        prog = make_program([
            (10, hc.OP_ADD_IMM),
            (0, hc.OP_STORE_SCRATCH),
            (7, hc.OP_SET_IMM),
            (0, hc.OP_SCRATCH_MINUS_RESULT),
            (0, hc.OP_STOP),
        ])
        assert prog.eval_lane(0, 0) == 3

    def test_shl_scratch(self):
        prog = make_program([
            (2, hc.OP_ADD_IMM),
            (0, hc.OP_STORE_SCRATCH),
            (3, hc.OP_SET_IMM),
            (0, hc.OP_SHL_SCRATCH),
            (0, hc.OP_STOP),
        ])
        assert prog.eval_lane(0, 0) == 12

    def test_shr_scratch(self):
        prog = make_program([
            (2, hc.OP_ADD_IMM),
            (0, hc.OP_STORE_SCRATCH),
            (12, hc.OP_SET_IMM),
            (0, hc.OP_SHR_SCRATCH),
            (0, hc.OP_STOP),
        ])
        assert prog.eval_lane(0, 0) == 3

    def test_sub_scratch(self):
        prog = make_program([
            (2, hc.OP_ADD_IMM),
            (0, hc.OP_STORE_SCRATCH),
            (10, hc.OP_SET_IMM),
            (0, hc.OP_SUB_SCRATCH),
            (0, hc.OP_STOP),
        ])
        assert prog.eval_lane(0, 0) == 8

    def test_bit_shuffle(self):
        """result=0b1010, param=0b0110 → (2*(10&~6)) | (3 & 5) = 16|1 = 17。"""
        prog = make_program([
            (10, hc.OP_SET_IMM),
            (0b0110, hc.OP_BIT_SHUFFLE),
            (0, hc.OP_STOP),
        ])
        assert prog.eval_lane(0, 0) == 17

    def test_table_imm(self):
        ctx = [0] * 16
        ctx[3] = 0xABCD
        prog = make_program([(3, hc.OP_TABLE_IMM), (0, hc.OP_STOP)], context=ctx)
        assert prog.eval_lane(0, 0) == 0xABCD

    def test_table_masked(self):
        ctx = [0] * 16
        ctx[1] = 0xCAFE
        # result=5, param=3 → context[5 & 3] == context[1]
        prog = make_program([
            (5, hc.OP_SET_IMM),
            (3, hc.OP_TABLE_MASKED),
            (0, hc.OP_STOP),
        ], context=ctx)
        assert prog.eval_lane(0, 0) == 0xCAFE

    def test_table_index_out_of_range(self):
        prog = make_program([(99, hc.OP_TABLE_IMM), (0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="context 索引越界"):
            prog.eval_lane(0, 0)

    def test_recurse_adds_nested_result(self):
        prog = make_program([
            (5, hc.OP_ADD_IMM),
            (0, hc.OP_RECURSE),
            (3, hc.OP_ADD_IMM),
            (0, hc.OP_STOP),
        ])
        assert prog.eval_lane(0, 0) == 8

    def test_unknown_opcode_rejected(self):
        prog = make_program([(0, 0x12345), (0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="未知 Drip op"):
            prog.eval_lane(0, 0)

    def test_lane_index_out_of_range(self):
        prog = make_program([(0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="lane 越界"):
            prog.eval_lane(200, 0)

    def test_seed_only_affects_lanes_that_read_it(self):
        prog = make_program([
            (0, hc.OP_SET_SEED),
            (1, hc.OP_ADD_IMM),
            (0, hc.OP_STOP),
        ])
        assert prog.eval_lane(0, 0x10) == 0x11


class TestFilterRuntimeState:
    def test_bulk_xor(self, program):
        state = program.build_filter_state(0x12345678, 1)
        fs = hc.FilterRuntimeState(state)
        # split=0，全部走 boundary1；bulk key 全是 0，boundary 也全是 0
        # 所以数据会被 boundary 的 rotated key（key_byte=0→0xA5）异或
        data = bytearray(b"\x00" * 16)
        fs.apply(data, 0)
        assert any(b != 0 for b in data)

    def test_empty_data(self, program):
        fs = hc.FilterRuntimeState(program.build_filter_state(1, 1))
        fs.apply(bytearray(), 0)  # 不应抛异常

    def test_rejects_short_seed(self):
        with pytest.raises(hc.Hxv4Error, match="48"):
            hc.FilterRuntimeState(b"\x00" * 10)

    def test_boundary_bytes_hit_their_positions(self):
        """pos0/pos1 处的额外字节异或必须落在正确下标上。"""
        seed = make_seed(boundary1=boundary_value(2, 6, 0x11, 0x22, 0x33))
        data = bytearray(16)
        hc.FilterRuntimeState(seed).apply(data, 0)
        assert data[0] == 0x11            # rotated bulk key
        assert data[2] == 0x11 ^ 0x22     # pos0 额外异或
        assert data[6] == 0x11 ^ 0x33     # pos1 额外异或
        assert data[1] == 0x11            # 未受影响

    def test_null_mode_zeroes_boundary_bytes(self):
        """null_mode 下 byte0/byte1 必须归零，否则会污染明文。"""
        seed = make_seed(
            boundary1=boundary_value(2, 6, 0x00, 0x22, 0x33), null_mode=True
        )
        data = bytearray(16)
        hc.FilterRuntimeState(seed).apply(data, 0)
        assert data == bytearray(16)      # key_byte 也是 0，全零

    def test_split_inside_chunk_switches_key(self):
        """跨 split 的一整块要分段用两个 boundary 的 key。"""
        seed = make_seed(
            boundary0=boundary_value(0, 1, 0x11, 0, 0),
            boundary1=boundary_value(0, 1, 0x22, 0, 0),
            split=4,
        )
        data = bytearray(8)
        hc.FilterRuntimeState(seed).apply(data, 0)
        assert bytes(data[:4]) == b"\x11" * 4
        assert bytes(data[4:]) == b"\x22" * 4

    def test_offset_after_split_uses_boundary1_only(self):
        seed = make_seed(
            boundary0=boundary_value(0, 1, 0x11, 0, 0),
            boundary1=boundary_value(0, 1, 0x22, 0, 0),
            split=4,
        )
        data = bytearray(4)
        hc.FilterRuntimeState(seed).apply(data, 8)
        assert bytes(data) == b"\x22" * 4

    def test_offset_before_split_beyond_end_uses_boundary0_only(self):
        seed = make_seed(
            boundary0=boundary_value(0, 1, 0x11, 0, 0),
            boundary1=boundary_value(0, 1, 0x22, 0, 0),
            split=64,
        )
        data = bytearray(4)
        hc.FilterRuntimeState(seed).apply(data, 0)
        assert bytes(data) == b"\x11" * 4

    def test_bulk_key_respects_logical_offset(self):
        """bulk key 按文件逻辑 offset 取值，不是按缓冲区下标。"""
        bulk = bytes(range(16))
        # null_mode 让 boundary 的 key/额外字节全为 0，只留 bulk key 生效
        seed = make_seed(bulk=bulk, bulk_active=True, null_mode=True)
        data = bytearray(4)
        hc.FilterRuntimeState(seed).apply(data, 8)
        assert bytes(data) == bytes(bulk[8:12])

    def test_bulk_key_ignored_past_its_end(self):
        """offset 超出 bulk key 长度时不应越界，也不应异或。"""
        bulk = bytes(range(16))
        seed = make_seed(bulk=bulk, bulk_active=True, null_mode=True)
        data = bytearray(4)
        hc.FilterRuntimeState(seed).apply(data, 32)
        assert bytes(data) == b"\x00" * 4

    def test_apply_is_involutive(self):
        """同样的 state 连做两次 = 还原明文（filter 的本质性质）。"""
        seed = make_seed(
            boundary0=boundary_value(3, 9, 0x5A, 0x11, 0x22),
            boundary1=boundary_value(1, 4, 0xC3, 0x33, 0x44),
            split=5,
            bulk=bytes(range(16)),
            bulk_active=True,
        )
        fs = hc.FilterRuntimeState(seed)
        original = bytes(range(32))
        data = bytearray(original)
        fs.apply(data, 0)
        assert bytes(data) != original
        fs.apply(data, 0)
        assert bytes(data) == original

    def test_zero_size_boundary_is_noop(self):
        fs = hc.FilterRuntimeState(make_seed(boundary1=boundary_value(0, 1, 0xFF, 1, 1)))
        data = bytearray(4)
        fs._apply_boundary(data, fs.boundary1, chunk_start=0, buf=0, size=0)
        assert bytes(data) == b"\x00" * 4


class TestTjsReader:
    def test_null(self):
        assert hc._TjsReader(b"\x00").value() is None
        assert hc._TjsReader(b"\x01").value() is None

    def test_string(self):
        assert hc._TjsReader(tjs_str("キリキリ")).value() == "キリキリ"

    def test_octet(self):
        assert hc._TjsReader(tjs(b"\x00\x01\xff")).value() == b"\x00\x01\xff"

    def test_int64(self):
        assert hc._TjsReader(tjs(-5)).value() == -5

    def test_double(self):
        assert hc._TjsReader(tjs(1.5)).value() == 1.5

    def test_array(self):
        assert hc._TjsReader(tjs([1, 2, 3])).value() == [1, 2, 3]

    def test_dictionary(self):
        assert hc._TjsReader(tjs({"k": 7})).value() == {"k": 7}

    def test_unknown_tag(self):
        with pytest.raises(hc.Hxv4Error, match="未知 TJS Variant tag"):
            hc._TjsReader(b"\x7f").value()

    def test_truncated_payload(self):
        with pytest.raises(hc.Hxv4Error, match="截断"):
            hc._TjsReader(tjs_str("abc")[:-2]).value()

    def test_negative_string_length(self):
        with pytest.raises(hc.Hxv4Error, match="长度为负"):
            hc._TjsReader(b"\x02" + struct.pack(">i", -1)).value()

    def test_negative_octet_length(self):
        with pytest.raises(hc.Hxv4Error, match="octet"):
            hc._TjsReader(b"\x03" + struct.pack(">i", -1)).value()

    def test_negative_array_length(self):
        with pytest.raises(hc.Hxv4Error, match="数组"):
            hc._TjsReader(b"\x81" + struct.pack(">i", -1)).value()

    def test_negative_dict_length(self):
        with pytest.raises(hc.Hxv4Error, match="字典"):
            hc._TjsReader(b"\xC1" + struct.pack(">i", -1)).value()


class TestDecryptPayload:
    def test_rejects_short_payload(self, program):
        # 缺 PyCryptodome 时，decrypt 会先报「需要 PyCryptodome」，
        # 走不到长度校验分支——必须跳过，否则 CI（未装该包）必红。
        pytest.importorskip("Crypto.Cipher.ChaCha20_Poly1305")
        with pytest.raises(hc.Hxv4Error, match="太短"):
            hc.decrypt_hxv4_payload(b"\x00" * 20, 0, program)

    def test_missing_pycryptodome_is_explained(self, program, monkeypatch):
        """没装 PyCryptodome 时要给出可操作的提示，而不是裸 ImportError。"""
        monkeypatch.setitem(sys.modules, "Crypto.Cipher", None)
        with pytest.raises(hc.Hxv4Error, match="PyCryptodome"):
            hc.decrypt_hxv4_payload(b"\x00" * 64, 0, program)

    def test_roundtrip_with_real_cipher(self, program):
        """用 program 自带的 key/nonce 走一遍 XChaCha20-Poly1305 往返。"""
        pytest.importorskip("Crypto.Cipher.ChaCha20_Poly1305")
        from Crypto.Cipher import ChaCha20_Poly1305

        key = program.hxv4_key or hc.HXV4_KEY
        nonce = (program.hxv4_nonces or hc.HXV4_NONCES)[0]
        plain = b"hello hxv4 table"
        cipher = ChaCha20_Poly1305.new(key=key, nonce=nonce)
        ct, tag = cipher.encrypt_and_digest(plain)
        assert hc.decrypt_hxv4_payload(tag + ct, 0, program) == plain

    def test_roundtrip_falls_back_to_builtin_key(self):
        """program 不带 key/nonce 时必须用模块内置常量（真实 HXV4 表即如此）。"""
        pytest.importorskip("Crypto.Cipher.ChaCha20_Poly1305")
        from Crypto.Cipher import ChaCha20_Poly1305

        prog = make_program([(0, hc.OP_STOP)])
        assert prog.hxv4_key is None and not prog.hxv4_nonces
        plain = b"builtin key path"
        cipher = ChaCha20_Poly1305.new(key=hc.HXV4_KEY, nonce=hc.HXV4_NONCES[1])
        ct, tag = cipher.encrypt_and_digest(plain)
        # flags=1 → 选 HXV4_NONCES[1]
        assert hc.decrypt_hxv4_payload(tag + ct, 1, prog) == plain

    def test_tampered_tag_is_rejected(self, program):
        pytest.importorskip("Crypto.Cipher.ChaCha20_Poly1305")
        from Crypto.Cipher import ChaCha20_Poly1305

        key = program.hxv4_key or hc.HXV4_KEY
        nonce = (program.hxv4_nonces or hc.HXV4_NONCES)[0]
        plain = b"hello hxv4 table"
        cipher = ChaCha20_Poly1305.new(key=key, nonce=nonce)
        ct, tag = cipher.encrypt_and_digest(plain)
        with pytest.raises(ValueError):
            hc.decrypt_hxv4_payload(bytes([tag[0] ^ 0xFF]) + tag[1:] + ct, 0, program)


class TestParseHxv4Table:
    """``parse_hxv4_table`` 的结构校验与索引映射。

    XChaCha20 交给 PyCryptodome，这里把解密层换成恒等函数，
    专注验证「解密之后」的 zlib / TJS / 条目映射逻辑。
    """

    @pytest.fixture(autouse=True)
    def _identity_decrypt(self, monkeypatch):
        plain: dict[str, bytes] = {"data": b""}

        def fake_decrypt(payload, flags, program):
            return plain["data"]

        monkeypatch.setattr(hc, "decrypt_hxv4_payload", fake_decrypt)
        self.plain = plain

    def table(self, value, names=("a.bin", "b.bin"), archive=b"\x00" * 4):
        plain = hxv4_plain(value)
        program = make_program([(0, hc.OP_STOP)])
        # archive 的切片长度由 descriptor_size 决定，直接用明文长度即可
        return hc.parse_hxv4_table(
            archive, 0, len(archive), 1, list(names), program,
        )

    def set_plain(self, data: bytes) -> None:
        self.plain["data"] = data

    def test_maps_filter_flags_to_entry_keys(self):
        # 结构: [group_idx, group]，group = [pair_idx, pair]，pair = [packed, key]
        value = [0, [0, [0x0000, 100], 1, [0x0001, 200]]]
        self.set_plain(hxv4_plain(value))
        program = make_program([(0, hc.OP_STOP)])
        result = hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1,
                                    ["a.bin", "b.bin"], program)
        assert result == {0: 100, 1: 200}

    def test_archive_slot_nonzero_is_skipped(self):
        """packed 高位非 0 表示属于其它归档，不能误当成条目索引。"""
        value = [0, [0, [0x0001_0000, 100], 1, [0x0001, 200]]]
        self.set_plain(hxv4_plain(value))
        program = make_program([(0, hc.OP_STOP)])
        result = hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1,
                                    ["a.bin", "b.bin"], program)
        assert result == {1: 200}

    def test_startup_tjs_offsets_by_one(self):
        """第二个条目名为 startup.tjs 时整体偏移 1（外部工具判据）。"""
        value = [0, [0, [0x0000, 100], 1, [0x0001, 200]]]
        self.set_plain(hxv4_plain(value))
        program = make_program([(0, hc.OP_STOP)])
        result = hc.parse_hxv4_table(
            b"\x00" * 8, 0, 8, 1, ["startup_0", "startup.tjs", "c.bin"], program
        )
        assert result == {1: 100, 2: 200}

    def test_out_of_range_index_dropped(self):
        value = [0, [0, [0x0000, 100], 1, [0x0009, 200]]]
        self.set_plain(hxv4_plain(value))
        program = make_program([(0, hc.OP_STOP)])
        result = hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1,
                                    ["a.bin", "b.bin"], program)
        assert result == {0: 100}

    def test_plain_too_short(self):
        self.set_plain(b"\x00" * 2)
        program = make_program([(0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="太短"):
            hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1, ["a"], program)

    def test_size_mismatch(self):
        blob = tjs([0, []])
        self.set_plain(struct.pack("<I", len(blob) + 1) + zlib.compress(blob))
        program = make_program([(0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="大小不符"):
            hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1, ["a"], program)

    def test_table_not_a_list(self):
        self.set_plain(hxv4_plain(5))
        program = make_program([(0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="表结构异常"):
            hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1, ["a"], program)

    def test_table_odd_length(self):
        self.set_plain(hxv4_plain([0]))
        program = make_program([(0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="表结构异常"):
            hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1, ["a"], program)

    def test_group_not_a_list(self):
        self.set_plain(hxv4_plain([0, 5]))
        program = make_program([(0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="group 结构异常"):
            hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1, ["a"], program)

    def test_group_odd_length(self):
        self.set_plain(hxv4_plain([0, [0]]))
        program = make_program([(0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="group 结构异常"):
            hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1, ["a"], program)

    @pytest.mark.parametrize("record", [5, [1], [1, 2, 3], ["x", 2], [0, "y"]])
    def test_record_structure_invalid(self, record):
        self.set_plain(hxv4_plain([0, [0, record]]))
        program = make_program([(0, hc.OP_STOP)])
        with pytest.raises(hc.Hxv4Error, match="record 结构异常"):
            hc.parse_hxv4_table(b"\x00" * 8, 0, 8, 1, ["a"], program)


class TestBuildFilterStates:
    def test_builds_state_per_entry(self, program, monkeypatch):
        monkeypatch.setattr(
            hc, "parse_hxv4_table", lambda *a, **kw: {0: 0x1234, 1: 0x5678}
        )
        entries = [SimpleNamespace(name="a.bin"), SimpleNamespace(name="b.bin")]
        states = hc.build_filter_states(
            b"\x00" * 8, entries,
            descriptor_offset=0, descriptor_size=8, descriptor_flags=1,
            program=program,
        )
        assert set(states) == {0, 1}
        assert all(isinstance(s, hc.FilterRuntimeState) for s in states.values())

    def test_open_flag_override_changes_state(self, monkeypatch):
        """显式 open_flag 应覆盖 descriptor_flags & 1。"""
        prog = make_sensitive_program(holder=[1, 2, 0x1000, 0x2000, 5, 6])
        monkeypatch.setattr(hc, "parse_hxv4_table", lambda *a, **kw: {0: 0x1234})
        entries = [SimpleNamespace(name="a.bin")]
        s1 = hc.build_filter_states(
            b"\x00" * 8, entries, descriptor_offset=0, descriptor_size=8,
            descriptor_flags=1, program=prog, open_flag=0,
        )[0]
        s2 = hc.build_filter_states(
            b"\x00" * 8, entries, descriptor_offset=0, descriptor_size=8,
            descriptor_flags=1, program=prog, open_flag=1,
        )[0]
        assert s1.boundary0 != s2.boundary0 or s1.boundary1 != s2.boundary1


class TestKeyLoading:
    def test_drip_program_json_passthrough(self):
        from unigal.core.keys import load_key_file

        p = DATA / "drip_program_test.json"
        result = load_key_file(p)
        assert isinstance(result, str)
        assert Path(result) == p
