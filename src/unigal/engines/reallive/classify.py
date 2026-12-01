"""RealLive 资源分类。

RealLive 归档里的路径通常是：

    bg\\bg001.g00        -> 背景
    cg\\ev001a.g00       -> 事件 CG
    char\\s01a.g00       -> 立绘
    bgm\\bgm01.ogg       -> 音频
    voice\\ voiced\\...  -> 音频
    seen.txt / nscript.dat -> 剧本
    gui\\...             -> 系统 UI
"""

from __future__ import annotations

from unigal.core.models import ResourceKind

_EXT_KIND = {
    "ogg": ResourceKind.AUDIO,
    "wav": ResourceKind.AUDIO,
    "mp3": ResourceKind.AUDIO,
    "opus": ResourceKind.AUDIO,
    "flac": ResourceKind.AUDIO,
    "mpg": ResourceKind.VIDEO,
    "mpeg": ResourceKind.VIDEO,
    "avi": ResourceKind.VIDEO,
    "txt": ResourceKind.SCRIPT,
    "ks": ResourceKind.SCRIPT,
    "dat": ResourceKind.SCRIPT,
    "ttf": ResourceKind.SYSTEM_UI,
    "otf": ResourceKind.SYSTEM_UI,
}

_DIR_KIND = {
    "bg": ResourceKind.BACKGROUND,
    "background": ResourceKind.BACKGROUND,
    "cg": ResourceKind.EVENT_CG,
    "ev": ResourceKind.EVENT_CG,
    "event": ResourceKind.EVENT_CG,
    "char": ResourceKind.CHARACTER,
    "chara": ResourceKind.CHARACTER,
    "sprite": ResourceKind.CHARACTER,
    "bgm": ResourceKind.AUDIO,
    "sfx": ResourceKind.AUDIO,
    "se": ResourceKind.AUDIO,
    "voice": ResourceKind.AUDIO,
    "voiced": ResourceKind.AUDIO,
    "gui": ResourceKind.SYSTEM_UI,
    "system": ResourceKind.SYSTEM_UI,
    "font": ResourceKind.SYSTEM_UI,
}

_IMAGE_EXT = {"g00", "png", "jpg", "jpeg", "webp", "bmp"}


def classify(path: str) -> ResourceKind:
    """按归档内路径返回资源类别。"""
    lowered = path.replace("\\", "/").lower()
    parts = [p for p in lowered.split("/") if p]
    ext = lowered.rsplit(".", 1)[-1] if "." in lowered else ""

    if ext in _EXT_KIND:
        return _EXT_KIND[ext]

    for part in parts[:-1]:
        if part in _DIR_KIND:
            return _DIR_KIND[part]

    if ext in _IMAGE_EXT:
        stem = parts[-1] if parts else ""
        if stem.startswith(("ev", "cg")):
            return ResourceKind.EVENT_CG
        if stem.startswith(("bg", "hak")):
            return ResourceKind.BACKGROUND
        if stem.startswith(("s", "ch", "st")):
            return ResourceKind.CHARACTER
        return ResourceKind.MISC

    return ResourceKind.OTHER
