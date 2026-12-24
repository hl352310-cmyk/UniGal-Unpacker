"""密钥文件准备逻辑回归测试。

Bug 背景：CLI/GUI 用 ``load_key_file()`` 处理 ``xp3filter.tjs``，
把它提前解析成 ECB 整数数组。对普通 Cxdec 没问题，但千恋万花用的
是 SenrenCxCrypt，需要整份 TJS 脚本字节码——提前提取 ECB 会走错
分支，输出 112 个 hash 名的加密垃圾文件（用户报告 D:\\1）。

修法：``prepare_key_file()`` 对 .tjs 返回路径字符串，由适配器按
引擎选择解密路径。
"""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from tests._samples import sample_root

from unigal.core.keys import prepare_key_file, load_tjs_key_file


class TestPrepareKeyFile:
    def test_tjs_returns_path_not_ecb(self, tmp_path):
        """关键回归：.tjs 必须传路径，不能提前提取 ECB。"""
        tjs = tmp_path / "xp3filter.tjs"
        ecb = ", ".join(f"0x{i & 0xFF:02X}" for i in range(4096))
        tjs.write_text(f"var tempBlock = [{ecb}];", encoding="utf-8")

        result = prepare_key_file(tjs)
        assert isinstance(result, str), "TJS 密钥必须传路径字符串"
        assert result == str(tjs)

    def test_binary_block_returns_ints(self, tmp_path):
        """普通二进制密钥块仍返回整数列表（保持兼容）。"""
        block = tmp_path / "key.bin"
        block.write_bytes(struct.pack("<1024I", *range(1024)))
        result = prepare_key_file(block)
        assert isinstance(result, list)
        assert len(result) == 1024
        assert result[:3] == [0, 1, 2]

    def test_json_returns_path(self, tmp_path):
        """HXV4 drip_program.json 也传路径。"""
        j = tmp_path / "drip_program.json"
        j.write_text("{}", encoding="utf-8")
        result = prepare_key_file(j)
        assert result == str(j)

    def test_tjs_ecb_still_extractable(self, tmp_path):
        """load_tjs_key_file 本身仍可用（适配器内部用）。"""
        tjs = tmp_path / "xp3filter.tjs"
        ecb = ", ".join(f"0x{i & 0xFF:02X}" for i in range(4096))
        tjs.write_text(f"var tempBlock = [{ecb}];", encoding="utf-8")
        assert len(load_tjs_key_file(tjs)) == 1024


class TestSenrenRealSample:
    SAMPLE = sample_root("") / "(無修正ゲーム) 千恋万花 中国語版/evimage1080.xp3"
    KEY = (
        sample_root("")
        / "(無修正ゲーム) 千恋万花 中国語版/解密补丁备份/xp3filter.tjs"
    )

    @pytest.mark.skipif(
        not (SAMPLE.exists() and KEY.exists()), reason="本机无该加密样本"
    )
    def test_cli_style_key_decrypts(self, tmp_path):
        """端到端：模拟 CLI 传 prepare_key_file 的结果，必须解出 PNG。"""
        from unigal import default_registry
        from unigal.core.orchestrator import Orchestrator

        key = prepare_key_file(self.KEY)
        result = Orchestrator(default_registry()).unpack(
            self.SAMPLE, tmp_path / "out", key=key, classify=False
        )
        assert len(result.items) > 100
        pngs = [
            p for p in (tmp_path / "out").glob("*")
            if p.is_file() and p.read_bytes()[:4] == b"\x89PNG"
        ]
        assert len(pngs) > 100, f"应解出大量 PNG，实得 {len(pngs)}"
        # 文件名应从 hash 恢复为可读名
        assert any(not __import__("re").fullmatch(r"[0-9a-f]{32}", p.stem)
                   for p in pngs), "文件名没有恢复"
