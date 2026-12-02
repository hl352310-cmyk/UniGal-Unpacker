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


def is_container(path: str | Path) -> bool:
    return Path(path).suffix.lower() in CONTAINER_EXTS


def rar_backend_available() -> bool:
    """检测 RAR 解压后端是否可用。

    rarfile 自身不含解压引擎，需系统提供 unrar.exe / unar / bsdtar。
    """
    try:
        import rarfile
        setup = rarfile.tool_setup()
        return any(
            setup.get_tool(name) for name in ("unrar", "unar", "bsdtar")
        )
    except Exception:
        return False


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


def _extract_rar(path: Path, dest: Path, limit: int = DEFAULT_MAX_TOTAL_SIZE) -> None:
    try:
        import rarfile
    except ImportError as e:
        raise ContainerError("处理 RAR 需要安装 rarfile") from e
    try:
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
    except Exception as e:
        if isinstance(e, ContainerError):
            raise
        raise ContainerError(f"RAR 解压失败（可能需要 unrar 工具）: {e}") from e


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
    if not is_container(path):
        yield path
        return

    with tempfile.TemporaryDirectory(prefix="unigal_container_") as tmp:
        dest = Path(tmp)
        ext = path.suffix.lower()
        if ext == ".zip":
            _extract_zip(path, dest, max_total_size)
        elif ext == ".rar":
            _extract_rar(path, dest, max_total_size)
        elif ext == ".7z":
            _extract_7z(path, dest, max_total_size)
        else:
            raise ContainerError(f"不支持的压缩包格式: {ext}")
        yield dest
