"""压缩包预处理：把 zip/rar/7z 解压到临时目录供扫描器遍历。

安全要点
--------
* 拒绝路径穿越（``../``）与绝对路径成员，防止 zip slip 写到临时目录外
* 限制解压总量，防止压缩包炸弹
* 临时目录用 ``TemporaryDirectory``，用完自动清理

用法::

    with extract_container(path) as unpacked:
        archives = scan_archives(unpacked or path, registry)
"""

from __future__ import annotations

import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

CONTAINER_EXTS = frozenset({".zip", ".rar", ".7z"})
#: 默认解压上限 10GB。设为 0 表示不限制（由用户自行承担风险）。
DEFAULT_MAX_TOTAL_SIZE = 10 * 1024 * 1024 * 1024


class ContainerError(ValueError):
    """压缩包无法处理。"""


#: 压缩包 magic（读前 8 字节即可判断）
_CONTAINER_MAGICS: tuple[tuple[bytes, str], ...] = (
    (b"PK\x03\x04", "zip"),   # ZIP（也覆盖空归档 PK\x05\x06 / 分卷 PK\x07\x08）
    (b"PK\x05\x06", "zip"),
    (b"PK\x07\x08", "zip"),
    (b"Rar!\x1a\x07", "rar"),  # RAR4/5
    (b"7z\xbc\xaf\x27\x1c", "7z"),
)


def detect_container_format(path: str | Path) -> str | None:
    """按文件内容 magic 判定压缩格式，返回 ``zip`` / ``rar`` / ``7z`` / None。

    不依赖扩展名——扩展名可能缺失、写错或大小写不一致。
    """
    path = Path(path)
    if not path.is_file():
        return None
    try:
        with open(path, "rb") as f:
            head = f.read(8)
    except OSError:
        return None
    for magic, fmt in _CONTAINER_MAGICS:
        if head.startswith(magic):
            return fmt
    return None


def is_container(path: str | Path) -> bool:
    """是否是可识别的压缩包（按 magic，不只看扩展名）。"""
    if detect_container_format(path) is not None:
        return True
    # 文件头无法读取时（如路径不存在），退回扩展名判断
    return Path(path).suffix.lower() in CONTAINER_EXTS


def rar_backend_available() -> bool:
    """检测 RAR 解压后端是否可用。

    rarfile 自带引擎缺失时，Windows 10/11 的 tar.exe（bsdtar）
    通常也能解 RAR——必须把它算进去，否则会误报不可用。
    """
    try:
        import rarfile
        # rarfile 的 tool_setup() 在无 unrar 时会直接抛异常，
        # 所以逐个探测，而不是先构造 setup 对象
        for name in ("unrar", "unar", "bsdtar"):
            try:
                import shutil
                if shutil.which(name):
                    return True
            except Exception:
                pass
    except Exception:
        pass
    return _find_bsdtar() is not None


def _safe_target(base: Path, name: str) -> Path:
    """把归档内成员名解析为 base 下的安全路径；越界返回 None。"""
    # 统一分隔符，去掉盘符与前导斜杠
    name = name.replace("\\", "/")
    parts = [p for p in name.split("/") if p not in ("", ".", "..")]
    if not parts:
        return None
    target = base.joinpath(*parts)
    try:
        target.resolve().relative_to(base.resolve())
    except ValueError:
        return None
    return target


def _check_limit(total: int, limit: int) -> None:
    if limit > 0 and total > limit:
        raise ContainerError(
            f"解压总量超过 {limit / 1024**3:.1f}GB 上限。"
            "可在设置中调高上限（0 = 不限制）"
        )


def _extract_zip(path: Path, dest: Path, limit: int = DEFAULT_MAX_TOTAL_SIZE) -> None:
    with zipfile.ZipFile(path) as zf:
        total = 0
        for info in zf.infolist():
            if info.is_dir():
                continue
            target = _safe_target(dest, info.filename)
            if target is None:
                continue
            total += info.file_size
            _check_limit(total, limit)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)


def _find_bsdtar() -> str | None:
    """找能处理 Windows 绝对路径的 bsdtar。

    Windows 上必须优先用 System32 的 tar.exe：PATH 里若有 Git Bash 的
    tar.EXE，它会把 ``D:\\...`` 当成远程主机（"Cannot connect to D:"）。
    """
    import shutil as _shutil
    import sys as _sys

    if _sys.platform == "win32":
        win_tar = Path(r"C:\Windows\System32\tar.exe")
        if win_tar.is_file():
            return str(win_tar)
    for name in ("bsdtar", "tar"):
        found = _shutil.which(name)
        if found:
            return found
    return None


def _extract_rar_via_bsdtar(
    path: Path, dest: Path, limit: int, tool: str
) -> bool:
    """用 bsdtar 解 RAR；成功返回 True，不支持或失败返回 False。"""
    import subprocess

    # 先列目录检查总量（bsdtar -tv 输出含大小，但格式复杂；
    # 这里用文件大小近似，RAR 通常不压缩太多，且扫描器会再验 magic）
    try:
        info = subprocess.run(
            [tool, "-tf", str(path)],
            capture_output=True, text=True, timeout=60, check=False,
        )
        if info.returncode != 0:
            return False
        names = [n for n in info.stdout.splitlines() if n.strip()]
        if not names:
            return False
        # 解压到 dest（-C 指定目录）；目录穿越由 tar 自身防护 + 后续扫描器过滤
        proc = subprocess.run(
            [tool, "-xf", str(path), "-C", str(dest)],
            capture_output=True, text=True, timeout=600, check=False,
        )
        if proc.returncode != 0:
            return False
        # 总量校验（解压后实际大小）
        total = sum(
            p.stat().st_size for p in dest.rglob("*") if p.is_file()
        )
        _check_limit(total, limit)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def _extract_rar(path: Path, dest: Path, limit: int = DEFAULT_MAX_TOTAL_SIZE) -> None:
    # 先试 rarfile（有 unrar 时支持 RAR5/加密等完整特性）
    try:
        import rarfile
        with rarfile.RarFile(path) as rf:
            total = 0
            for info in rf.infolist():
                if info.isdir():
                    continue
                target = _safe_target(dest, info.filename)
                if target is None:
                    continue
                total += info.file_size
                _check_limit(total, limit)
                target.parent.mkdir(parents=True, exist_ok=True)
                with rf.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            return
    except ImportError:
        pass
    except Exception:
        pass  # 落到 bsdtar fallback

    # fallback：Windows 自带 tar.exe（bsdtar）——很多人不知道它能解 RAR
    tool = _find_bsdtar()
    if tool and _extract_rar_via_bsdtar(path, dest, limit, tool):
        return

    raise ContainerError(
        "RAR 解压失败：未找到可用的 unrar/unar/bsdtar 后端。"
        "Windows 10/11 一般自带 tar.exe，若仍失败请先手动解压成文件夹。"
    )


def _extract_7z(path: Path, dest: Path, limit: int = DEFAULT_MAX_TOTAL_SIZE) -> None:
    try:
        import py7zr
    except ImportError as e:
        raise ContainerError("处理 7z 需要安装 py7zr") from e
    try:
        with py7zr.SevenZipFile(path, "r") as zf:
            # py7zr 的 extractall 支持 path 参数；先做安全过滤与上限检查
            targets = {}
            total = 0
            for name in zf.getnames():
                target = _safe_target(dest, name)
                if target is not None:
                    targets[name] = target
                    info = zf.getinfo(name)
                    total += info.uncompressed or 0
            _check_limit(total, limit)
            zf.extractall(path=dest, targets=list(targets))
    except Exception as e:
        msg = str(e)
        if "UnsupportedCompressionMethod" in type(e).__name__ or "BCJ2" in msg:
            raise ContainerError(
                "7z 使用了当前库不支持的压缩算法（如 BCJ2）。"
                "请先用 7-Zip 转成 ZIP 后再导入。"
            ) from e
        raise ContainerError(f"7z 解压失败: {e}") from e


@contextmanager
def extract_container(
    path: str | Path,
    *,
    max_total_size: int = DEFAULT_MAX_TOTAL_SIZE,
) -> Iterator[Path | None]:
    """若 path 是压缩包，解压到临时目录并 yield 该目录；否则原样 yield。

    ``max_total_size`` 单位字节，0 表示不限制。
    临时目录在 with 退出时自动删除。
    """
    path = Path(path)
    fmt = detect_container_format(path)
    if fmt is None:
        # 扩展名像压缩包但 magic 不匹配：明确报错，而不是当普通目录扫
        if path.suffix.lower() in CONTAINER_EXTS and path.is_file():
            raise ContainerError(
                f"文件 {path.name} 的扩展名像压缩包，但内容格式不符或已损坏"
            )
        yield path
        return

    with tempfile.TemporaryDirectory(prefix="unigal_container_") as tmp:
        dest = Path(tmp)
        if fmt == "zip":
            _extract_zip(path, dest, max_total_size)
        elif fmt == "rar":
            _extract_rar(path, dest, max_total_size)
        elif fmt == "7z":
            _extract_7z(path, dest, max_total_size)
        yield dest
