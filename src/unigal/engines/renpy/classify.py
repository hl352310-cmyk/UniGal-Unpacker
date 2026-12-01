"""Ren'Py 资源分类：根据归档内路径归类。

Ren'Py 工程结构相对规整，归档内的路径基本就是 ``game/`` 下的相对路径：

    images/bg/school.png          -> 背景
    images/cg/cg_01.png           -> 事件 CG
    images/characters/eileen.png  -> 角色立绘
    audio/voice/e_001.ogg         -> 音频
    gui/frame.png                 -> 系统 UI
    script.rpyc                   -> 剧本
    tl/chinese/script.rpyc        -> 剧本（翻译）
    fonts/DejaVuSans.ttf          -> 系统 UI

注意 Ren'Py 的图片文件名常带空格（``images/bg room.png``），
这里统一按扩展名 + 目录 + 关键词三级判断，不做文件名格式假设。
"""

from __future__ import annotations

from unigal.core.models import ResourceKind

#: 扩展名 -> 类别（优先级最高：脚本/音频/视频按类型即可判定）
_EXT_KIND = {
    "rpy": ResourceKind.SCRIPT,
    "rpyc": ResourceKind.SCRIPT,
    "rpym": ResourceKind.SCRIPT,
    "rpymc": ResourceKind.SCRIPT,
    "ogg": ResourceKind.AUDIO,
    "opus": ResourceKind.AUDIO,
    "mp3": ResourceKind.AUDIO,
    "wav": ResourceKind.AUDIO,
    "flac": ResourceKind.AUDIO,
    "m4a": ResourceKind.AUDIO,
    "aac": ResourceKind.AUDIO,
    "webm": ResourceKind.VIDEO,
    "mp4": ResourceKind.VIDEO,
    "ogv": ResourceKind.VIDEO,
    "avi": ResourceKind.VIDEO,
    "mkv": ResourceKind.VIDEO,
    "mng": ResourceKind.VIDEO,
}

#: 目录名 -> 类别
_DIR_KIND = {
    "images": None,  # 占位：images 下再看子目录/关键词
    "image": None,
    "bg": ResourceKind.BACKGROUND,
    "background": ResourceKind.BACKGROUND,
    "backgrounds": ResourceKind.BACKGROUND,
    "cg": ResourceKind.EVENT_CG,
    "ev": ResourceKind.EVENT_CG,
    "event": ResourceKind.EVENT_CG,
    "characters": ResourceKind.CHARACTER,
    "character": ResourceKind.CHARACTER,
    "chara": ResourceKind.CHARACTER,
    "sprites": ResourceKind.CHARACTER,
    "sprite": ResourceKind.CHARACTER,
    "side": ResourceKind.CHARACTER,
    "audio": ResourceKind.AUDIO,
    "sound": ResourceKind.AUDIO,
    "sounds": ResourceKind.AUDIO,
    "voice": ResourceKind.AUDIO,
    "voices": ResourceKind.AUDIO,
    "music": ResourceKind.AUDIO,
    "bgm": ResourceKind.AUDIO,
    "sfx": ResourceKind.AUDIO,
    "movies": ResourceKind.VIDEO,
    "movie": ResourceKind.VIDEO,
    "video": ResourceKind.VIDEO,
    "gui": ResourceKind.SYSTEM_UI,
    "fonts": ResourceKind.SYSTEM_UI,
    "font": ResourceKind.SYSTEM_UI,
    "cache": ResourceKind.SYSTEM_UI,
    "saves": ResourceKind.SYSTEM_UI,
    "tl": ResourceKind.SCRIPT,
}

#: 路径关键词 -> 类别（目录无法判定时兜底）
_PATH_KEYWORDS = (
    ("cg", ResourceKind.EVENT_CG),
    ("event", ResourceKind.EVENT_CG),
    ("background", ResourceKind.BACKGROUND),
    ("-bg-", ResourceKind.BACKGROUND),
    ("sprite", ResourceKind.CHARACTER),
    ("chara", ResourceKind.CHARACTER),
    ("icon", ResourceKind.SYSTEM_UI),
    ("button", ResourceKind.SYSTEM_UI),
    ("logo", ResourceKind.SYSTEM_UI),
    ("ui", ResourceKind.SYSTEM_UI),
)

#: 图片扩展名（用于把无法归类的图片归入 misc）
_IMAGE_EXT = {"png", "jpg", "jpeg", "webp", "avif", "bmp", "gif", "svg", "psd"}


def classify(path: str) -> ResourceKind:
    """根据归档内路径判断资源类别。

    参数
    ----
    path:
        归档内完整路径，使用正斜杠，如 ``images/bg/school.png``。
    """
    path = path.replace("\\", "/")
    parts = path.split("/")
    filename = parts[-1]
    dirs = [d.lower() for d in parts[:-1]]

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    # 1. 扩展名可直接定性（脚本 / 音频 / 视频）
    kind = _EXT_KIND.get(ext)
    if kind is not None:
        return kind

    # 2. 目录层级（从最深处往上找，跳过 images 这种纯容器目录）
    for d in reversed(dirs):
        if d in _DIR_KIND:
            mapped = _DIR_KIND[d]
            if mapped is not None:
                return mapped
            break  # 命中 images 容器，交给关键词判断

    # 3. 全路径关键词兜底
    lowered = path.lower()
    for keyword, mapped in _PATH_KEYWORDS:
        if keyword in lowered:
            return mapped

    # 4. 图片类归杂项（Ren'Py 里常见命名随意，不硬猜）
    if ext in _IMAGE_EXT:
        return ResourceKind.MISC

    return ResourceKind.OTHER
