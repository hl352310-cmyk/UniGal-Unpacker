"""路径安全工具：把归档内的文件名转成可安全落盘的相对路径。

为什么需要它
------------
归档内的文件名来自磁盘上的第三方文件，**不可信**。恶意或畸形的归档可能包含：

- 路径穿越：``../../.ssh/authorized_keys``
- 绝对路径：``/etc/passwd``、``C:\\Windows\\System32\\drivers\\etc\\hosts``
- Windows 非法字符：``a<b>c|d?e*f"g``
- Windows 保留设备名：``CON``、``NUL``、``COM1``
- 超长单段名（>255 字节），在多数文件系统上会写入失败
- 空段 / ``.`` / 结尾点与空格（Windows 会静默截断，造成同名冲突）

本模块把这些情况统一清洗成「一定落在输出目录之内」的安全相对路径，
并且不抛异常——畸形名字降级处理，尽最大努力保留可读性。

设计原则
--------
1. **永不逃逸**：结果路径拼接在 ``output_dir`` 之后，必然仍是其子路径。
2. **不抛异常**：清洗失败时返回占位名，而不是中断整个解包流程。
3. **可读性优先**：尽量保留原始层级结构，只清洗有问题的字符。
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

__all__ = [
    "PathAllocator",
    "safe_relative_path",
    "sanitize_segment",
    "unique_path",
    "MAX_SEGMENT_LEN",
]

#: 单个路径段的最大长度。多数文件系统的上限是 255 字节，
#: 这里留出余量（UTF-8 下一个中文占 3 字节）。
MAX_SEGMENT_LEN = 120

#: Windows 下不允许出现在文件名里的字符（含 ASCII 控制字符）
_INVALID_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')

#: Windows 保留设备名（不区分大小写，且带扩展名同样保留，如 ``CON.txt``）
_RESERVED_NAMES = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"com{i}" for i in range(1, 10)]
    + [f"lpt{i}" for i in range(1, 10)]
)

#: 清洗后名字为空时使用的占位名
_FALLBACK_NAME = "_unnamed"


def sanitize_segment(segment: str) -> str:
    """清洗单个路径段，返回可安全落盘的名字。

    清洗规则依次为：Unicode 规范化 → 替换非法字符 → 去掉结尾点/空格
    → 处理保留设备名 → 截断超长名字（保留扩展名）。

    返回空字符串表示该段应被丢弃（如 ``.``、``..``）。
    """
    if not segment:
        return ""

    # 1. Unicode 规范化：避免「看起来一样、字节不同」的重名
    name = unicodedata.normalize("NFC", segment)

    # 2. 非法字符替换为下划线
    name = _INVALID_CHARS.sub("_", name)

    # 3. 去掉首尾空白；结尾的点在 Windows 上会被静默吞掉，会导致重名冲突
    name = name.strip().rstrip(". ")

    if not name or name in (".", ".."):
        return ""

    # 4. 保留设备名：加前缀而不是丢弃，尽量保留信息
    stem = name.split(".", 1)[0].lower()
    if stem in _RESERVED_NAMES:
        name = f"_{name}"

    # 5. 超长名字截断，但保留扩展名
    if len(name.encode("utf-8", "ignore")) > MAX_SEGMENT_LEN:
        name = _truncate(name, MAX_SEGMENT_LEN)

    return name


def _truncate(name: str, limit: int) -> str:
    """按 UTF-8 字节数截断名字，尽量保留扩展名。"""
    suffix = ""
    dot = name.rfind(".")
    # 只在扩展名自身不长时才当作扩展名处理，避免 "a.b.c.d..." 误判
    if 0 < dot < len(name) - 1 and len(name) - dot <= 16:
        suffix = name[dot:]
        base = name[:dot]
    else:
        base = name

    budget = max(1, limit - len(suffix.encode("utf-8", "ignore")))
    out: list[str] = []
    used = 0
    for ch in base:
        n = len(ch.encode("utf-8", "ignore"))
        if used + n > budget:
            break
        out.append(ch)
        used += n
    return "".join(out) + suffix


def safe_relative_path(name: str, *, fallback: str = _FALLBACK_NAME) -> Path:
    """把归档内文件名转换为安全的**相对**路径。

    参数
    ----
    name:
        归档内的原始文件名，可含 ``/`` 或 ``\\`` 分隔符。
    fallback:
        清洗后什么都不剩时使用的占位名。

    返回
    ----
    一个 POSIX 风格的相对 :class:`Path`，保证：

    - 不是绝对路径、不含盘符
    - 不含 ``..`` 段
    - 至少含一个有效段
    """
    if not name:
        return Path(fallback)

    # 统一分隔符；同时处理 Windows 盘符前缀（C:/x -> /x）
    normalized = str(name).replace("\\", "/")
    if len(normalized) >= 2 and normalized[1] == ":":
        normalized = normalized[2:]

    parts: list[str] = []
    for raw in normalized.split("/"):
        seg = sanitize_segment(raw)
        if seg:  # 空 / "." / ".." 都被 sanitize_segment 过滤掉
            parts.append(seg)

    if not parts:
        return Path(fallback)

    return Path(*parts)


def unique_path(path: Path) -> Path:
    """若 ``path`` 已存在，追加 ``(1)``、``(2)`` ... 直到不冲突。

    用于清洗后多个不同原名可能塌缩成同一路径的情况
    （例如 ``a?.png`` 与 ``a*.png`` 都变成 ``a_.png``）。
    """
    if not path.exists():
        return path

    stem, suffix = path.stem, path.suffix
    for i in range(1, 10_000):
        candidate = path.with_name(f"{stem}({i}){suffix}")
        if not candidate.exists():
            return candidate
    # 极端情况：放弃去重，交给上层覆盖
    return path


class PathAllocator:
    """在单个输出目录内分配互不冲突的落盘路径。

    只记录**本次解包过程中**已经分配过的路径，因此：

    - 不会因为目录里已有旧文件而改名（重复解包仍然是覆盖，符合直觉）
    - 但同一个归档内两个不同原名清洗后撞车时，第二个会得到 ``(1)`` 后缀

    用法::

        alloc = PathAllocator(output_dir)
        out_path = alloc.allocate("cg/ev/a?.png")   # -> <out>/cg/ev/a_.png
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self._used: set[str] = set()
        self._made_dirs: set[Path] = set()

    def ensure_parent(self, path: Path) -> None:
        """确保 ``path`` 的父目录存在，同一目录只 mkdir 一次。

        批量解包动辄数千个条目（kif 的 pcm_b.int 有 5700 条），
        逐文件 ``parent.mkdir(parents=True, exist_ok=True)`` 的系统调用
        开销实测占解包时间的 30% 以上。这里按目录去重，只建一次。

        注意：**不能**把 ``root`` 预置为已创建——调用方传入的目录
        可能尚不存在，预置会让首个文件的父目录被误判为已存在。
        """
        parent = path.parent
        if parent not in self._made_dirs:
            parent.mkdir(parents=True, exist_ok=True)
            self._made_dirs.add(parent)

    def allocate(self, name: str) -> Path:
        """把归档内文件名分配为一个安全、唯一的输出路径。"""
        rel = safe_relative_path(name)
        key = rel.as_posix().lower()  # Windows 大小写不敏感，按小写去重

        if key not in self._used:
            self._used.add(key)
            return self.root / rel

        stem, suffix = rel.stem, rel.suffix
        for i in range(1, 10_000):
            candidate = rel.with_name(f"{stem}({i}){suffix}")
            ckey = candidate.as_posix().lower()
            if ckey not in self._used:
                self._used.add(ckey)
                return self.root / candidate

        # 兜底：理论上不可达
        fallback = rel.with_name(f"{stem}_{len(self._used)}{suffix}")
        self._used.add(fallback.as_posix().lower())
        return self.root / fallback

