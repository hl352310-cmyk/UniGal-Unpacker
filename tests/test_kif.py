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
        ]:
            name, _ = kif._best_name(raw)
            assert name.lower() == want.lower()


def _build_encrypted_kif(entries: list[tuple[str, bytes]], seed: int = 0x12345678) -> bytes:
    """构造加密 KIF：Beaufort 混淆名字 + Blowfish 加密索引/载荷。"""
    bf = blowfish.Blowfish(kif._file_key(seed))
    count = len(entries) + 1  # 含 __key__.dat
    idx = bytearray()
    data = bytearray()
    base = 8 + count * kif.RECORD

    # entry0: __key__.dat，size 字段存 seed
    idx += b"__key__.dat".ljust(kif.NAME_FIELD, b"\0")
    idx += struct.pack("<II", 0, seed)

    for i, (name, payload) in enumerate(entries, start=1):
        shift = i * 7 % 52
        obf = kif._dec_name(name.encode("latin-1"), shift)
        idx += obf.ljust(kif.NAME_FIELD, b"\0")
        off = base + len(data)
        enc_payload = bytearray(payload)
        for j in range(0, len(enc_payload) - 7, 8):
            enc_payload[j:j + 8] = bf.encipher_block(bytes(enc_payload[j:j + 8]))
        # 解密时先 (enc_off + i) 再 decipher，所以加密后要减 i
        enc = bf.encipher_block(struct.pack("<II", off, len(payload)))
        enc_off, enc_size = struct.unpack("<II", enc)
        idx += struct.pack("<II", (enc_off - i) & 0xFFFFFFFF, enc_size)
        data += enc_payload
    return b"KIF\0" + struct.pack("<I", count) + bytes(idx) + bytes(data)


class TestSyntheticEncryptedKif:
    def test_parse_and_extract(self):
        blob = _build_encrypted_kif([("adv.xml", b"<?xml version=\"1.0\"?>"), ("test.ogg", b"OggS" + b"\0" * 20)])
        arc = kif.parse_kif(blob)
        assert arc.encrypted
        assert len(arc.entries) == 2
        names = [e.name.lower() for e in arc.entries]
        assert "adv.xml" in names and "test.ogg" in names
        for e in arc.entries:
            content = kif.extract(blob, e, arc)
            assert content.startswith(b"<?xml") if e.name.lower().endswith("xml") else content.startswith(b"OggS")

    def test_adapter_list_and_unpack(self, tmp_path):
        blob = _build_encrypted_kif([("adv.xml", b"<?xml version=\"1.0\"?>")])
        p = tmp_path / "synthetic.int"
        p.write_bytes(blob)
        ad = KifAdapter()
        entries = ad.list_entries(p)
        assert len(entries) == 1
        assert entries[0].name.lower() == "adv.xml"
        result = ad.unpack(p, tmp_path / "out")
        assert result.failed == 0
        assert len(result.items) == 1
        assert result.items[0].path.read_bytes().startswith(b"<?xml")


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
