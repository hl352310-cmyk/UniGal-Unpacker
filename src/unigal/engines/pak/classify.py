"""PAK 资源分类（白色相簿2）。

归档内文件名以 `.tga` 图片为主，还有 `.ogg` 音频、`.txt` 脚本、
`.amp` 视频等。按扩展名 + 文件名前缀判断。
"""

from __future__ import annotations

from unigal.core.models import ResourceKind

_EXT_KIND = {
    "ogg": ResourceKind.AUDIO,
    "wav": ResourceKind.AUDIO,
    "mp3": ResourceKind.AUDIO,
    "txt": ResourceKind.SCRIPT,
    "ks": ResourceKind.SCRIPT,
    "dat": ResourceKind.SCRIPT,
    "amp": ResourceKind.VIDEO,
    "mpg": ResourceKind.VIDEO,
    "ttf": ResourceKind.SYSTEM_UI,
    "fnt": ResourceKind.SYSTEM_UI,
    "scc": ResourceKind.OTHER,
}

_IMAGE_EXT = {"tga", "png", "jpg", "jpeg", "bmp"}


def classify(path: str) -> ResourceKind:
    lowered = path.replace("\\", "/").lower()
    stem = lowered.rsplit("/", 1)[-1]
    ext = stem.rsplit(".", 1)[-1] if "." in stem else ""

    if ext in _EXT_KIND:
        return _EXT_KIND[ext]

    if ext in _IMAGE_EXT:
        # 白色相簿2 命名约定：Bxxxxxx=背景, A/Cxxxxxx=CG, bxxxxxx=立绘?
        if stem.startswith("bg") or stem.startswith("b0"):
            return ResourceKind.BACKGROUND
        if stem.startswith(("ev", "cg", "a0", "c0")):
            return ResourceKind.EVENT_CG
        if stem.startswith(("ch", "aco")):
            return ResourceKind.CHARACTER
        return ResourceKind.MISC

    return ResourceKind.OTHER
