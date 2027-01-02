"""HXV4 drip_program.json 一键生成（把外部工具链的多步流程固化）。

``unigal`` 本身内置了 HXV4 解密（DripValue VM + filter state + Hxv4 表），
但每个游戏、每个版本的 ``drip_program.json`` 不同，必须用外部工具链现场
派生。本脚本把 ``docs/HXV4.md`` 里手写的多步命令收拢成一条命令：

1. 调 ``cxdec-hxv4-static-analysis`` 的 ``static_xp3_recover.py`` 静态恢复
   （PE -> bres -> bootstrap.dll + ``static_recover.summary.json``）
2. 用 **.NET 8 x86** 构建并运行 ``FilterManagerDerive`` 派生
   ``drip_program.json``（x86 必需：bootstrap DLL 是 32 位 PE）
3. 用 ``unigal`` 自己的 ``DripProgram.load`` 校验产物能被正常加载

前置条件（工具不满足时给出明确报错，不会静默产出坏文件）:
- Python 依赖：``pycryptodome``、``Pillow``（装 unigal 的依赖即可）
- 外部仓库：``hktkqj/cxdec-hxv4-static-analysis``
- x86 .NET 8 SDK/运行时（``dotnet.exe`` 必须能作为 x86 进程启动）

用法::

    python tools/hxv4_program.py --exe "<游戏目录>/<游戏>.exe" --work-dir work/hxv4

默认按以下顺序自动探测外部工具与 dotnet，可用参数或环境变量覆盖:
``--tool-dir`` / ``HXV4_TOOL_DIR``（默认仓库同级 ``cxdec-hxv4-static-analysis``）、
``--dotnet`` / ``HXV4_DOTNET``（默认仓库同级 ``dotnet-x86/dotnet.exe``），
再回退到 ``PATH`` 里的 ``dotnet``。

产出::

    <work-dir>/static_recover.summary.json
    <work-dir>/bootstrap.dll
    <work-dir>/drip_program.json      # 可直接传给 unigal：--key-file drip_program.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

TOOL_ENV = "HXV4_TOOL_DIR"
DOTNET_ENV = "HXV4_DOTNET"

#: 外部工具仓库里的关键文件（相对工具根目录）
_RECOVER_SCRIPT = Path("src/static_extract/static_xp3_recover.py")
_DERIVE_CSPROJ = Path("tools/FilterManagerDerive/FilterManagerDerive.csproj")
_DERIVE_DLL = Path("tools/FilterManagerDerive/bin/Debug/net8.0/FilterManagerDerive.dll")

#: 产物文件名
SUMMARY_NAME = "static_recover.summary.json"
BOOTSTRAP_DLL = "bootstrap.dll"
PROGRAM_NAME = "drip_program.json"


class Hxv4PipelineError(RuntimeError):
    """流水线前置检查或某一步执行失败。"""


def _candidates(explicit: str | None, env_name: str, names: list[str]) -> list[Path]:
    """按「显式参数 → 环境变量 → 仓库同级目录」的顺序给出候选路径。"""
    out: list[Path] = []
    if explicit:
        out.append(Path(explicit))
    env_value = os.environ.get(env_name)
    if env_value:
        out.append(Path(env_value))
    for name in names:
        out.append(ROOT.parent / name)
    return out


def find_tool_dir(explicit: str | None = None) -> Path:
    """定位外部工具仓库根目录，并校验关键文件存在。"""
    for cand in _candidates(explicit, TOOL_ENV, ["cxdec-hxv4-static-analysis"]):
        if (cand / _RECOVER_SCRIPT).is_file() and (cand / _DERIVE_CSPROJ).is_file():
            return cand
    raise Hxv4PipelineError(
        "找不到 cxdec-hxv4-static-analysis（含 src/static_extract/static_xp3_recover.py "
        "与 tools/FilterManagerDerive/FilterManagerDerive.csproj）。"
        "请用 --tool-dir 指定，或设置环境变量 HXV4_TOOL_DIR；"
        "仓库获取方式见 docs/HXV4.md。"
    )


def find_dotnet(explicit: str | None = None) -> Path:
    """定位 .NET 8 x86 的 dotnet 可执行文件。"""
    for cand in _candidates(explicit, DOTNET_ENV, ["dotnet-x86/dotnet.exe"]):
        if cand.is_file():
            return cand
    which = shutil.which("dotnet")
    if which:
        return Path(which)
    raise Hxv4PipelineError(
        "找不到 x86 版 dotnet（HXV4 的 bootstrap DLL 是 32 位 PE，必须用 x86 进程加载）。"
        "请用 --dotnet 指定，或设置环境变量 HXV4_DOTNET；"
        "安装方式见 docs/HXV4.md。"
    )


def run_command(cmd: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess:
    """执行子进程；失败时抛 Hxv4PipelineError（带命令与输出尾部）。"""
    print("$", " ".join(str(c) for c in cmd), flush=True)
    cp = subprocess.run(
        [str(c) for c in cmd],
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if cp.returncode != 0:
        tail = "\n".join((cp.stdout or "").splitlines()[-15:]
                         + (cp.stderr or "").splitlines()[-15:])
        raise Hxv4PipelineError(
            f"命令失败（exit {cp.returncode}）: {' '.join(str(c) for c in cmd)}\n{tail}"
        )
    return cp


def read_summary(summary_path: Path) -> tuple[str, str]:
    """从 static_recover.summary.json 读取 (final_bootstrap, archive_unique_key)。"""
    if not summary_path.is_file():
        raise Hxv4PipelineError(f"静态恢复未产出 summary: {summary_path}")
    try:
        data = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise Hxv4PipelineError(f"summary 解析失败 {summary_path}: {e}") from e
    missing = [k for k in ("final_bootstrap", "archive_unique_key") if not data.get(k)]
    if missing:
        raise Hxv4PipelineError(f"summary 缺少字段 {missing}: {summary_path}")
    return str(data["final_bootstrap"]), str(data["archive_unique_key"])


def ensure_derive_dll(tool_dir: Path, dotnet: Path, *, rebuild: bool = False) -> Path:
    """确保 FilterManagerDerive 已构建（x86）；返回 dll 路径。"""
    dll = tool_dir / _DERIVE_DLL
    if dll.is_file() and not rebuild:
        print(f"[build] 复用已构建的 {dll.name}")
        return dll
    print("[build] 构建 FilterManagerDerive（x86）")
    run_command(
        [str(dotnet), "build", str(tool_dir / _DERIVE_CSPROJ), "-p:PlatformTarget=x86"],
        cwd=tool_dir,
    )
    if not dll.is_file():
        raise Hxv4PipelineError(f"构建后仍找不到 {dll}")
    return dll


def validate_program(path: Path):
    """用 unigal 的加载器校验 drip_program.json，返回 DripProgram。"""
    if not path.is_file():
        raise Hxv4PipelineError(f"未产出 {path}")
    from unigal.engines.kirikiri.hxv4_crypto import DripProgram, Hxv4Error

    try:
        program = DripProgram.load(path)
    except (Hxv4Error, ValueError, KeyError, TypeError, OSError) as e:
        raise Hxv4PipelineError(f"生成的 {path.name} 无法被 unigal 加载: {e}") from e
    if not program.hxv4_key:
        print("[warn] drip_program.json 未包含 hxv4_key（Hxv4 表解密可能需要）")
    return program


def generate(
    exe: Path,
    work_dir: Path,
    *,
    tool_dir: Path | None = None,
    dotnet: Path | None = None,
    out: Path | None = None,
    rebuild: bool = False,
) -> Path:
    """执行完整流水线，返回生成的 drip_program.json 路径。"""
    exe = Path(exe)
    if not exe.is_file():
        raise Hxv4PipelineError(f"游戏可执行文件不存在: {exe}")
    tool = find_tool_dir(str(tool_dir) if tool_dir else None)
    dn = find_dotnet(str(dotnet) if dotnet else None)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    print(f"[1/3] 静态恢复: {exe.name}")
    run_command([
        sys.executable,
        str(tool / _RECOVER_SCRIPT),
        "--exe", str(exe),
        "--work-dir", str(work_dir),
        "--skip-derive",
        "--debug",
    ], cwd=tool)

    summary_path = work_dir / SUMMARY_NAME
    final_bootstrap, archive_unique = read_summary(summary_path)
    bootstrap_dll = work_dir / BOOTSTRAP_DLL
    if not bootstrap_dll.is_file():
        raise Hxv4PipelineError(f"静态恢复未产出 {BOOTSTRAP_DLL}: {bootstrap_dll}")

    print("[2/3] 构建并运行 FilterManagerDerive（x86）")
    derive_dll = ensure_derive_dll(tool, dn, rebuild=rebuild)
    out_path = Path(out) if out else work_dir / PROGRAM_NAME
    run_command([
        str(dn),
        str(derive_dll),
        "--dll", str(bootstrap_dll),
        "--out", str(out_path),
        "--bootstrap-text", final_bootstrap,
        "--archive-text", archive_unique,
    ], cwd=tool)

    print("[3/3] 校验 drip_program.json")
    program = validate_program(out_path)
    print(
        f"[done] {out_path}\n"
        f"       lanes={len(program.lanes)} "
        f"context_u32={len(program.context_u32)} "
        f"hxv4_key={'yes' if program.hxv4_key else 'no'}\n"
        "       用法: unigal unpack data.xp3 --key-file drip_program.json -o out_dir"
    )
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", required=True, help="游戏主程序 PE 路径")
    parser.add_argument("--work-dir", required=True, help="工作目录（放中间产物与结果）")
    parser.add_argument("--out", help="drip_program.json 输出路径（默认 <work-dir>/drip_program.json）")
    parser.add_argument("--tool-dir", help="cxdec-hxv4-static-analysis 根目录")
    parser.add_argument("--dotnet", help="x86 版 dotnet 可执行文件路径")
    parser.add_argument("--rebuild", action="store_true", help="强制重新构建 FilterManagerDerive")
    args = parser.parse_args(argv)

    try:
        generate(
            Path(args.exe),
            Path(args.work_dir),
            tool_dir=Path(args.tool_dir) if args.tool_dir else None,
            dotnet=Path(args.dotnet) if args.dotnet else None,
            out=Path(args.out) if args.out else None,
            rebuild=args.rebuild,
        )
    except Hxv4PipelineError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
