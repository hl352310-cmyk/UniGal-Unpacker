"""HXV4 解包护栏测试（1.7.1 回归）。

背景：真实用户反馈 Sanoba Witch（Yuzusoft 的 Kirikiri 版，HXV4 加密）在
GUI 无密钥批量解包时产出 48k 个乱码密文文件且日志毫无提示。本文件锁定三
条护栏：

1. ``Xp3Entry.flags`` 从 info chunk 正确解析（bit31 = 受保护）；
2. HXV4 检测到但无 drip_program 时，条目一律 skip，不再写密文垃圾；
3. HXV4 filter 只作用于受保护条目——版权警告诱饵条目（flags=0）保持明文。

HXV4 真实解密链路（VM/filter state）见 ``test_hxv4_crypto.py``；
这里全部用合成 XP3 + 打桩 filter，不依赖真实游戏样本。
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

from unigal.engines.kirikiri import KirikiriAdapter, hxv4, hxv4_crypto, xp3

PROTECTED = 0x80000000


# --------------------------------------------------------------------------
# 合成 XP3 构造（真实布局；支持 per-entry flags 与额外顶层 chunk）
# --------------------------------------------------------------------------
def _chunk(magic: bytes, data: bytes) -> bytes:
    return magic + struct.pack("<Q", len(data)) + data


def _utf16le(s: str) -> bytes:
    return s.encode("utf-16-le") + b"\x00\x00"


def _build_xp3(
    files,
    *,
    extra_chunks: bytes = b"",
    compress_index: bool = True,
) -> bytes:
    """构造未加密 XP3。

    files: list of (name, content, compressed, flags)
    extra_chunks: 追加在索引末尾的原始 chunk 字节（如 Hxv4 描述符）。
    """
    entries = []
    for f in files:
        name, content, compressed, flags = f[0], f[1], f[2], f[3]
        adler = f[4] if len(f) > 4 else None
        entries.append({
            "name": name,
            "content": content,
            "comp_content": (zlib.compress(content) if compressed else content),
            "compressed": compressed,
            "flags": flags,
            # 可选第 5 位：伪造的 adler32（默认按真实内容计算）
            "adler": adler,
        })

    data = bytearray()
    for e in entries:
        e["rel_offset"] = len(data)
        data += e["comp_content"]

    index = bytearray()
    for e in entries:
        name_bytes = _utf16le(e["name"])

        info = struct.pack("<I", e["flags"])
        info += struct.pack("<Q", len(e["content"]))
        info += struct.pack("<Q", len(e["comp_content"]))
        info += struct.pack("<H", len(e["name"]))
        info += name_bytes

        body = _chunk(xp3.CHUNK_INFO, info)

        segm = struct.pack("<I", 1 if e["compressed"] else 0)
        segm += struct.pack("<Q", xp3.HEADER_SIZE + e["rel_offset"])
        segm += struct.pack("<Q", len(e["content"]))
        segm += struct.pack("<Q", len(e["comp_content"]))
        body += _chunk(xp3.CHUNK_SEGM, segm)

        adlr = e["adler"] if e["adler"] is not None else (
            zlib.adler32(e["content"]) & 0xFFFFFFFF
        )
        body += _chunk(xp3.CHUNK_ADLR, struct.pack("<I", adlr))
        body += _chunk(xp3.CHUNK_TIME, struct.pack("<Q", 0))

        index += _chunk(xp3.CHUNK_FILE, body)

    index += extra_chunks

    index_offset = xp3.HEADER_SIZE + len(data)
    if compress_index:
        comp = zlib.compress(bytes(index))
        wrapper = (
            b"\x01"
            + struct.pack("<Q", len(comp))
            + struct.pack("<Q", len(index))
            + comp
        )
    else:
        wrapper = b"\x00" + struct.pack("<Q", len(index)) + bytes(index)

    return xp3.MAGIC + struct.pack("<Q", index_offset) + bytes(data) + wrapper


def _hxv4_chunk() -> bytes:
    """最小 Hxv4 描述符 chunk（u64 offset + u32 size + u16 flags）。"""
    return _chunk(b"Hxv4", struct.pack("<Q", 0x11) + struct.pack("<I", 0x22) + struct.pack("<H", 1))


def _fake_program():
    """全 STOP lane 的 DripProgram（解密不走真实 VM，只做类型占位）。"""
    return hxv4_crypto.DripProgram(
        holder_words=[0] * 6,
        context_u32=[0] * 16,
        lanes=[[] for _ in range(128)],
    )


class _FakeFilterState:
    """打桩 filter state：与 0xFF 异或，可断言「套没套 filter」。"""

    def apply(self, buf: bytearray, offset: int) -> None:
        for i in range(len(buf)):
            buf[i] ^= 0xFF


def _write_archive(tmp_path: Path, raw: bytes) -> Path:
    p = tmp_path / "archive.xp3"
    p.write_bytes(raw)
    return p


# --------------------------------------------------------------------------
# 1. flags 解析
# --------------------------------------------------------------------------
class TestFlagsParsing:
    def test_flags_preserved(self, tmp_path):
        raw = _build_xp3([
            ("decoy.txt", b"plain decoy", False, 0),
            ("prot.dat", b"secret", False, PROTECTED),
        ])
        entries, _ = xp3.parse_xp3(_write_archive(tmp_path, raw).read_bytes())
        assert [e.flags for e in entries] == [0, PROTECTED]

    def test_flags_default_zero_on_old_archives(self, tmp_path):
        # 无 info chunk 的退化条目：flags 应保持 0 而不是报错
        raw = _build_xp3([("a.txt", b"aaa", False, 0)])
        entries, _ = xp3.parse_xp3(_write_archive(tmp_path, raw).read_bytes())
        assert entries[0].flags == 0
        assert entries[0].name == "a.txt"


# --------------------------------------------------------------------------
# 2. HXV4 无密钥：整体 skip，不写密文垃圾
# --------------------------------------------------------------------------
class TestHxv4WithoutKeySkips:
    def test_skips_all_entries_and_warns(self, tmp_path):
        raw = _build_xp3(
            [
                ("倀", b"Warning: decoy", False, 0),
                ("倁", b"\xfe\xfeencrypted", False, PROTECTED),
            ],
            extra_chunks=_hxv4_chunk(),
        )
        archive = _write_archive(tmp_path, raw)
        out = tmp_path / "out"

        seen: list[tuple[int, int]] = []
        result = KirikiriAdapter().unpack(
            archive, out, progress=lambda done, total: seen.append((done, total))
        )

        # 全部条目 skip：无产物、无 item（total 以写出的 item 计）
        assert result.total == 0
        assert result.skipped == 2
        assert result.failed == 0
        assert not [p for p in out.rglob("*") if p.is_file()]
        assert any("HXV4" in w for w in result.warnings)
        # 进度契约：终值必达 total
        assert seen[-1] == (2, 2)

    def test_non_hxv4_unaffected(self, tmp_path):
        # 没有 Hxv4 chunk 的普通包照常解出
        raw = _build_xp3([("bg.png", b"\x89PNG\r\n\x1a\nrest", False, 0)])
        archive = _write_archive(tmp_path, raw)
        out = tmp_path / "out"
        result = KirikiriAdapter().unpack(archive, out)
        assert result.total == 1
        assert result.skipped == 0
        assert (out / "bg.png").read_bytes() == b"\x89PNG\r\n\x1a\nrest"


# --------------------------------------------------------------------------
# 3. 有密钥：filter 只作用于受保护条目
# --------------------------------------------------------------------------
class TestHxv4FiltersOnlyProtected:
    def test_decoy_kept_plain_protected_filtered(self, tmp_path, monkeypatch):
        raw = _build_xp3(
            [
                ("倀", b"Warning: Extracting this archive may infringe", False, 0),
                # adler 故意写错（模拟真实 HXV4：密文的 adler 与密文不符，
                # 只有解密后才匹配；这里验证「不匹配就走 filter」）
                ("倁", b"PROTECTED-PAYLOAD", False, PROTECTED, 0xDEADBEEF),
            ],
            extra_chunks=_hxv4_chunk(),
        )
        archive = _write_archive(tmp_path, raw)
        out = tmp_path / "out"

        # 打桩：任何条目都能拿到 filter state（真实派生链路在
        # test_hxv4_crypto.py 已覆盖）；这里验证的是适配器的 flags 分流。
        monkeypatch.setattr(
            hxv4, "find_hxv4_descriptor", lambda data: (0x11, 0x22, 1)
        )
        monkeypatch.setattr(
            hxv4_crypto,
            "build_filter_states",
            lambda data, entries, **kw: {i: _FakeFilterState() for i in range(len(entries))},
        )

        result = KirikiriAdapter().unpack(archive, out, key=_fake_program())

        assert result.total == 2
        assert result.failed == 0
        decoy = (out / "倀").read_bytes()
        protected = (out / "倁").read_bytes()
        # flags=0 诱饵：保持明文，不被 filter 搅成乱码
        assert decoy == b"Warning: Extracting this archive may infringe"
        # flags=bit31 受保护条目：被 0xFF 异或（打桩 filter 生效）
        assert protected == bytes(b ^ 0xFF for b in b"PROTECTED-PAYLOAD")
