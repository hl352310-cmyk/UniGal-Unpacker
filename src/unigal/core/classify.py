"""通用扩展名资源分类器。

供没有专属分类规则的引擎适配器（keypak / kif / lac）使用，使 1.6.0 起
所有引擎在 ``classify=True`` 时都能给出一致的资源类别，而不是一律 ``OTHER``。
各引擎若有更精细的目录/命名规则，仍优先使用自己的 ``classify.py``。
"""

from __future__ import annotations

from .models import ResourceKind

_AUDIO = (".ogg", ".wav", ".mp3", ".flac", ".aac", ".m4a")
_VIDEO = (".mp4", ".avi", ".webm", ".mkv", ".wmv", ".ogv")
_IMAGE = (".png", ".jpg", ".jpeg", ".bmp", ".tga", ".webp", ".gif", ".pgd", ".pimg")
_SCRIPT = (".txt", ".csv", ".xml", ".json", ".scn", ".dsc", ".tjs", ".ks", ".rpy")


def classify_by_extension(name: str) -> ResourceKind:
    """按文件扩展名归类；未知扩展名返回 ``OTHER``。"""
    low = name.lower()
    if low.endswith(_AUDIO):
        return ResourceKind.AUDIO
    if low.endswith(_VIDEO):
        return ResourceKind.VIDEO
    if low.endswith(_IMAGE):
        return ResourceKind.EVENT_CG
    if low.endswith(_SCRIPT):
        return ResourceKind.SCRIPT
    return ResourceKind.OTHER
