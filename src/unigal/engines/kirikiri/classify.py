"""Kirikiri 资源分类：根据归档内路径与扩展名归类。

Kirikiri 游戏通常用目录名区分资源类型：
    evimage/  -> 事件CG（.pimg 或 .tlg）
    bgimage/  -> 背景
    fgimage/  -> 立绘前景（角色立绘）
    image/    -> 通用图片
    scenario/ -> 剧本（.ks / .scn）
    system/   -> 系统 UI
    voice/    -> 语音
    bgm/      -> 背景音乐
    video/    -> 视频

文件格式：
    .pimg = PSB 封装的图层（事件 CG / 立绘）
    .tlg  = TLG 图像（KrKr 专用图像格式）
    .scn  = PSB 封装的剧本
    .psb  = M2 通用结构化二进制
    .ks   = KAG 剧本
    .ogg  = 音频
    .amv  = 视频
"""

from __future__ import annotations

import re

from unigal.core.models import ResourceKind


# 目录名 -> 资源类别（小写）
_DIR_KIND = {
    "evimage": ResourceKind.EVENT_CG,
    "ev": ResourceKind.EVENT_CG,
    "event": ResourceKind.EVENT_CG,
    "bgimage": ResourceKind.BACKGROUND,
    "bg": ResourceKind.BACKGROUND,
    "background": ResourceKind.BACKGROUND,
    "fgimage": ResourceKind.CHARACTER,
    "fg": ResourceKind.CHARACTER,
    "chara": ResourceKind.CHARACTER,
    "character": ResourceKind.CHARACTER,
    "image": ResourceKind.MISC,
    "system": ResourceKind.SYSTEM_UI,
    "sys": ResourceKind.SYSTEM_UI,
    "scenario": ResourceKind.SCRIPT,
    "script": ResourceKind.SCRIPT,
    "voice": ResourceKind.AUDIO,
    "sound": ResourceKind.AUDIO,
    "bgm": ResourceKind.AUDIO,
    "video": ResourceKind.VIDEO,
    "movie": ResourceKind.VIDEO,
}

# 扩展名 -> 资源类别
_EXT_KIND = {
    "ogg": ResourceKind.AUDIO,
    "wav": ResourceKind.AUDIO,
    "mp3": ResourceKind.AUDIO,
    "amv": ResourceKind.VIDEO,
    "mp4": ResourceKind.VIDEO,
    "mng": ResourceKind.VIDEO,
    "ks": ResourceKind.SCRIPT,
    "scn": ResourceKind.SCRIPT,
    "tjs": ResourceKind.SCRIPT,
    "txt": ResourceKind.SCRIPT,
    # 图像格式
    "pimg": ResourceKind.EVENT_CG,
    "tlg": ResourceKind.MISC,     # TLG 需结合目录判断，默认归杂项
    "psb": ResourceKind.MISC,     # PSB 需结合目录判断
}

# 图片扩展名（用于兜底归杂项）
_IMAGE_EXT = {"png", "jpg", "jpeg", "bmp", "gif", "tlg", "pimg", "psb", "psd"}


def classify(path: str) -> ResourceKind:
    """根据归档内路径判断资源类别。"""
    path = path.replace("\\", "/").lower()
    parts = path.split("/")
    filename = parts[-1]
    dirs = parts[:-1]

    ext = filename.rsplit(".", 1)[-1] if "." in filename else ""

    # 1. 目录层级判断（从最深的目录往上匹配）
    for d in reversed(dirs):
        kind = _DIR_KIND.get(d)
        if kind is not None:
            # .scn 是剧本（PSB 封装），即使目录是 evimage 也优先剧本
            if ext == "scn":
                return ResourceKind.SCRIPT
            return kind

    # 2. 扩展名判断
    kind = _EXT_KIND.get(ext)
    if kind is not None:
        return kind

    # 3. 图片类归杂项
    if ext in _IMAGE_EXT:
        return ResourceKind.MISC

    return ResourceKind.OTHER
