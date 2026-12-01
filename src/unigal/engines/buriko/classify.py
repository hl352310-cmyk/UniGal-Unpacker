"""BURIKO ARC20 资源分类。"""

from __future__ import annotations

from unigal.core.models import ResourceKind

_IMAGE = (".bmp", ".png", ".jpg", ".tga")
_AUDIO = (".ogg", ".wav", ".mp3")


def classify(name: str) -> ResourceKind:
    low = name.lower()
    if low.endswith(_IMAGE):
        return ResourceKind.BACKGROUND
    if low.endswith(_AUDIO):
        return ResourceKind.AUDIO
    if low.endswith((".dsc", "_bp", ".scn", ".txt")):
        return ResourceKind.SCRIPT
    return ResourceKind.MISC
