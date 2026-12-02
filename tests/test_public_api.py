"""公共 API 冻结测试。

``docs/API-STABILITY.md`` 承诺的名字与签名必须保持稳定。
本测试防止重构时误删导出或改动关键签名。
"""

from __future__ import annotations

import inspect

import unigal
from unigal import Orchestrator


class TestFrozenExports:
    def test_all_documented_names_exist(self):
        documented = (
            "Orchestrator", "default_registry", "EngineRegistry", "EngineAdapter",
            "ArchiveEntry", "ResourceItem", "ResourceKind", "UnpackResult",
            "Capability", "UnpackerError", "UnknownEngineError",
            "KirikiriAdapter", "YuRisAdapter", "RenPyAdapter", "RealLiveAdapter",
            "PakAdapter", "PacSignedAdapter", "BurikoAdapter", "G00Adapter", "KeyPakAdapter", "KifAdapter", "LacAdapter", "OvkAdapter", "OwpAdapter", "__version__",
        )
        missing = [n for n in documented if not hasattr(unigal, n)]
        assert not missing, f"冻结 API 缺失: {missing}"

    def test_all_documented_names_in_all(self):
        """顶层 __all__ 也要包含这些名字（IDE 补全/star import 依赖它）。"""
        documented = {
            "Orchestrator", "default_registry", "EngineRegistry", "EngineAdapter",
            "ArchiveEntry", "ResourceItem", "ResourceKind", "UnpackResult",
            "Capability", "UnpackerError", "UnknownEngineError",
            "KirikiriAdapter", "YuRisAdapter", "RenPyAdapter", "RealLiveAdapter",
            "PakAdapter", "PacSignedAdapter", "BurikoAdapter", "G00Adapter", "KeyPakAdapter", "KifAdapter", "LacAdapter", "OvkAdapter", "OwpAdapter", "__version__",
        }
        assert documented <= set(unigal.__all__)

    def test_default_registry_has_all_engines(self):
        ids = {a.engine_id for a in unigal.default_registry().all()}
        assert ids == {"yu-ris", "kirikiri", "renpy", "reallive", "pak", "buriko", "g00", "keypak", "lac", "kif", "ovk", "owp", "pac_signed"}


class TestFrozenSignatures:
    def test_unpack_signature(self):
        params = inspect.signature(Orchestrator.unpack).parameters
        assert "archive_path" in params
        assert "output_dir" in params
        for kw in ("classify", "progress", "key", "report", "engine",
                   "include", "exclude", "debug_layers", "debug_boxes"):
            assert kw in params, f"unpack 缺少关键字参数 {kw}"
            assert params[kw].kind is inspect.Parameter.KEYWORD_ONLY

    def test_unpack_many_signature(self):
        params = inspect.signature(Orchestrator.unpack_many).parameters
        for kw in ("archive_paths", "output_base", "classify", "progress",
                   "key", "report", "engine", "include", "exclude"):
            assert kw in params, f"unpack_many 缺少参数 {kw}"

    def test_result_fields(self):
        from unigal import UnpackResult
        from pathlib import Path
        r = UnpackResult(archive_path=Path("x.xp3"), engine_name="test")
        for field in ("archive_path", "engine_name", "items", "output_dir",
                      "warnings", "skipped", "failed", "layers_debug"):
            assert hasattr(r, field), f"UnpackResult 缺少字段 {field}"
        assert hasattr(r, "count_by_kind")
        assert hasattr(r, "to_dict")
