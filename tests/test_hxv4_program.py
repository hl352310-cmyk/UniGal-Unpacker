"""``tools/hxv4_program.py`` 流水线编排护栏。

子进程全部用假的 ``run_command`` 替换，只验证命令顺序、参数拼装、
前置检查与产物校验；真实工具链的端到端验证见 ``docs/HXV4.md``。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

_TOOL_PY = Path(__file__).resolve().parents[1] / "tools" / "hxv4_program.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("unigal_hxv4_program", _TOOL_PY)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


hx = _load_module()


def _minimal_program() -> dict:
    return {
        "holder_words": [0] * 6,
        "context_u32": [0],
        "lanes": [{"records": []} for _ in range(128)],
    }


class FakeRunner:
    """模拟 static_xp3_recover / dotnet build / FilterManagerDerive。"""

    def __init__(self, work_dir: Path, *, program=None, fail_on: str = ""):
        self.work_dir = work_dir
        self.program = program if program is not None else _minimal_program()
        self.fail_on = fail_on
        self.calls: list[list[str]] = []

    def __call__(self, cmd, *, cwd=None):
        argv = [str(c) for c in cmd]
        self.calls.append(argv)
        joined = " ".join(argv)
        if self.fail_on and self.fail_on in joined:
            raise hx.Hxv4PipelineError("命令失败（模拟）")
        if "static_xp3_recover.py" in joined:
            self.work_dir.mkdir(parents=True, exist_ok=True)
            (self.work_dir / hx.SUMMARY_NAME).write_text(
                json.dumps({
                    "final_bootstrap": "BOOTSTRAP-TEXT",
                    "archive_unique_key": "{UNIQUE}",
                }),
                encoding="utf-8",
            )
            (self.work_dir / hx.BOOTSTRAP_DLL).write_bytes(b"MZ")
            return SimpleNamespace(returncode=0)
        if argv[1:2] == ["build"]:
            dll = Path(argv[2]).parent / "bin/Debug/net8.0/FilterManagerDerive.dll"
            dll.parent.mkdir(parents=True, exist_ok=True)
            dll.write_bytes(b"MZ")
            return SimpleNamespace(returncode=0)
        if "FilterManagerDerive.dll" in joined:
            out = Path(argv[argv.index("--out") + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(self.program), encoding="utf-8")
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(returncode=0)


@pytest.fixture
def env(tmp_path, monkeypatch):
    tool = tmp_path / "tool"
    (tool / "src/static_extract").mkdir(parents=True)
    (tool / "src/static_extract/static_xp3_recover.py").write_text("# fake")
    (tool / "tools/FilterManagerDerive").mkdir(parents=True)
    (tool / "tools/FilterManagerDerive/FilterManagerDerive.csproj").write_text("<x/>")
    dotnet = tmp_path / "dotnet.exe"
    dotnet.write_bytes(b"MZ")
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    work = tmp_path / "work"
    monkeypatch.delenv(hx.TOOL_ENV, raising=False)
    monkeypatch.delenv(hx.DOTNET_ENV, raising=False)
    return SimpleNamespace(tool=tool, dotnet=dotnet, exe=exe, work=work, tmp=tmp_path)


class TestFindToolDir:
    def test_explicit_path(self, env):
        assert hx.find_tool_dir(str(env.tool)) == env.tool

    def test_env_var(self, env, monkeypatch):
        monkeypatch.setenv(hx.TOOL_ENV, str(env.tool))
        assert hx.find_tool_dir() == env.tool

    def test_missing_mentions_how_to_fix(self, env, monkeypatch):
        monkeypatch.setattr(hx, "ROOT", env.tmp / "repo")
        with pytest.raises(hx.Hxv4PipelineError, match="HXV4_TOOL_DIR"):
            hx.find_tool_dir()


class TestFindDotnet:
    def test_explicit_path(self, env):
        assert hx.find_dotnet(str(env.dotnet)) == env.dotnet

    def test_not_found(self, env, monkeypatch):
        monkeypatch.setattr(hx, "ROOT", env.tmp / "repo")
        monkeypatch.setattr(hx.shutil, "which", lambda _name: None)
        with pytest.raises(hx.Hxv4PipelineError, match="x86"):
            hx.find_dotnet()


class TestGenerate:
    def test_happy_path_command_order(self, env, monkeypatch):
        runner = FakeRunner(env.work)
        monkeypatch.setattr(hx, "run_command", runner)

        out = hx.generate(env.exe, env.work, tool_dir=env.tool, dotnet=env.dotnet)

        assert out == env.work / hx.PROGRAM_NAME
        assert out.is_file()
        # 1) recover  2) build  3) derive
        assert "static_xp3_recover.py" in runner.calls[0][1]
        assert runner.calls[1][1] == "build"
        derive = runner.calls[2]
        assert derive[1].endswith("FilterManagerDerive.dll")
        assert derive[derive.index("--bootstrap-text") + 1] == "BOOTSTRAP-TEXT"
        assert derive[derive.index("--archive-text") + 1] == "{UNIQUE}"
        assert derive[derive.index("--dll") + 1] == str(env.work / hx.BOOTSTRAP_DLL)

    def test_recover_flags(self, env, monkeypatch):
        runner = FakeRunner(env.work)
        monkeypatch.setattr(hx, "run_command", runner)
        hx.generate(env.exe, env.work, tool_dir=env.tool, dotnet=env.dotnet)

        recover = runner.calls[0]
        assert recover[recover.index("--exe") + 1] == str(env.exe)
        assert recover[recover.index("--work-dir") + 1] == str(env.work)
        assert "--skip-derive" in recover
        assert "--debug" in recover

    def test_reuses_existing_dll(self, env, monkeypatch):
        dll = env.tool / hx._DERIVE_DLL
        dll.parent.mkdir(parents=True, exist_ok=True)
        dll.write_bytes(b"MZ")
        runner = FakeRunner(env.work)
        monkeypatch.setattr(hx, "run_command", runner)

        hx.generate(env.exe, env.work, tool_dir=env.tool, dotnet=env.dotnet)

        assert all(c[1:2] != ["build"] for c in runner.calls)

    def test_rebuild_forces_build(self, env, monkeypatch):
        dll = env.tool / hx._DERIVE_DLL
        dll.parent.mkdir(parents=True, exist_ok=True)
        dll.write_bytes(b"MZ")
        runner = FakeRunner(env.work)
        monkeypatch.setattr(hx, "run_command", runner)

        hx.generate(env.exe, env.work, tool_dir=env.tool, dotnet=env.dotnet, rebuild=True)

        assert any(c[1:2] == ["build"] for c in runner.calls)

    def test_custom_out_path(self, env, monkeypatch):
        monkeypatch.setattr(hx, "run_command", FakeRunner(env.work))
        out = env.tmp / "custom" / "prog.json"

        assert hx.generate(
            env.exe, env.work, tool_dir=env.tool, dotnet=env.dotnet, out=out
        ) == out
        assert out.is_file()

    def test_missing_exe_raises(self, env):
        with pytest.raises(hx.Hxv4PipelineError, match="游戏可执行文件不存在"):
            hx.generate(env.tmp / "nope.exe", env.work, tool_dir=env.tool, dotnet=env.dotnet)

    def test_recover_failure_propagates(self, env, monkeypatch):
        monkeypatch.setattr(hx, "run_command", FakeRunner(env.work, fail_on="static_xp3_recover"))
        with pytest.raises(hx.Hxv4PipelineError):
            hx.generate(env.exe, env.work, tool_dir=env.tool, dotnet=env.dotnet)

    def test_invalid_program_rejected(self, env, monkeypatch):
        bad = _minimal_program()
        bad["lanes"] = bad["lanes"][:3]
        monkeypatch.setattr(hx, "run_command", FakeRunner(env.work, program=bad))

        with pytest.raises(hx.Hxv4PipelineError, match="无法被 unigal 加载"):
            hx.generate(env.exe, env.work, tool_dir=env.tool, dotnet=env.dotnet)


class TestSummary:
    def test_missing_fields(self, tmp_path):
        p = tmp_path / "summary.json"
        p.write_text(json.dumps({"final_bootstrap": "x"}), encoding="utf-8")
        with pytest.raises(hx.Hxv4PipelineError, match="archive_unique_key"):
            hx.read_summary(p)

    def test_missing_file(self, tmp_path):
        with pytest.raises(hx.Hxv4PipelineError, match="未产出"):
            hx.read_summary(tmp_path / "none.json")


class TestMain:
    def test_error_exit_code(self, env, monkeypatch, capsys):
        monkeypatch.setattr(hx, "run_command", FakeRunner(env.work, fail_on="static_xp3_recover"))
        rc = hx.main([
            "--exe", str(env.exe), "--work-dir", str(env.work),
            "--tool-dir", str(env.tool), "--dotnet", str(env.dotnet),
        ])
        assert rc == 1
        assert "错误:" in capsys.readouterr().err

    def test_success_exit_code(self, env, monkeypatch):
        monkeypatch.setattr(hx, "run_command", FakeRunner(env.work))
        rc = hx.main([
            "--exe", str(env.exe), "--work-dir", str(env.work),
            "--tool-dir", str(env.tool), "--dotnet", str(env.dotnet),
        ])
        assert rc == 0
