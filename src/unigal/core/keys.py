"""密钥 / 解密材料的加载工具。

目前唯一的密钥形态是 Kirikiri Cxdec 的「密钥块」（EncryptionControlBlock）：

- 4096 字节，即 1024 个 little-endian u32
- 通常内嵌在游戏的 ``xp3filter.tjs`` 中，或由运行时 hook 导出

本模块只负责「把文件读成合适的内存表示」，不做任何解密判断，
方便 CLI 与 GUI 共用同一套逻辑。
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

__all__ = [
    "CXDEC_BLOCK_SIZE", "load_key_file", "load_tjs_key_file",
    "prepare_key_file",
]

#: Cxdec 密钥块字节数（1024 个 u32）
CXDEC_BLOCK_SIZE = 4096


def prepare_key_file(path: str | Path):
    """为适配器准备 ``key`` 参数（CLI/GUI 共用）。

    关键区别：``xp3filter.tjs`` 对普通 Cxdec 只是 ECB 来源，
    但对 SenrenCxCrypt（部分商业作品）需要整份 TJS 脚本的字节码，
    因此必须把**路径字符串**交给适配器，由它按引擎选择解密路径。
    若在这里提前 ``load_tjs_key_file`` 提取 ECB，会走错分支，
    解出来全是 hash 名的加密垃圾。
    """
    p = Path(path)
    if p.suffix.lower() == ".tjs":
        return str(p)
    return load_key_file(p)


def load_key_file(path: str | Path) -> list[int] | str:
    """读取密钥材料。

    返回 1024 个 u32 小端整数的列表（Cxdec），或 HXV4
    ``drip_program.json`` 的路径字符串（交给引擎适配器解析）。

    参数
    ----
    path:
        二进制密钥块、``xp3filter.tjs``，或 ``drip_program.json``。

    异常
    ----
    ValueError:
        长度不是 4 的倍数，或不足一个完整密钥块。
    OSError:
        文件无法读取。
    """
    path = Path(path)
    if path.suffix.lower() in (".tjs", ".txt"):
        return load_tjs_key_file(path)
    if path.suffix.lower() == ".json":
        # HXV4 drip_program.json：交给 KirikiriAdapter 解析为 DripProgram
        return str(path)
    raw = path.read_bytes()

    if not raw:
        raise ValueError("密钥块文件为空")
    if len(raw) % 4 != 0:
        raise ValueError(f"密钥块长度不是 4 的倍数: {len(raw)} 字节")
    if len(raw) < CXDEC_BLOCK_SIZE:
        raise ValueError(
            f"密钥块太小: {len(raw)} 字节（Cxdec 需要 {CXDEC_BLOCK_SIZE} 字节）"
        )

    count = len(raw) // 4
    return list(struct.unpack(f"<{count}I", raw))


def load_tjs_key_file(path: str | Path) -> list[int]:
    """从 ``xp3filter.tjs`` 里的 ``tempBlock`` 数组提取密钥块。

    这样不需要对游戏进程做运行时 dump：大多数带 Cxdec 的发行版会把
    4096 字节密钥块以十六进制数组的形式留在脚本里。
    """
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    match = re.search(r"var tempBlock = \[(.*?)\];", text, re.DOTALL)
    if not match:
        raise ValueError("未找到 tempBlock 数组")
    block = bytes(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", match.group(1)))
    if len(block) != CXDEC_BLOCK_SIZE:
        raise ValueError(f"密钥块大小错误: {len(block)}（应为 {CXDEC_BLOCK_SIZE}）")
    return list(struct.unpack(f"<{CXDEC_BLOCK_SIZE // 4}I", block))
