"""YU-RIS 资源分类：根据归档内路径与文件名规律归类。

基于《乌有乡》(Erewhon) 实际结构归纳。YU-RIS 游戏通常用**目录层级**
表达资源类别，而非文件名前缀：

    cg/ev/ev_ere_XX_YY.png     -> 事件CG（ev 目录）
    cg/bg/bg_NNNx.png          -> 背景（bg 目录）
    cg/thumb_cg/...            -> CG 缩略图
    cg/thumb_rp/...            -> 回放缩略图
    cg/tr/...                  -> 过渡转场
    cg/tip/...                 -> 提示教程
    st/（或角色编号目录）       -> 角色立绘
    cgsys/...                  -> 系统 UI
    ysbin/...                  -> 剧本/脚本

同时兼容「路径+文件名」被拼接成下划线前缀的变体（如
``cg_ev_ere_02_14``），以便对已归类的文件也能正确识别。
"""

from __future__ import annotations

import re

from unigal.core.models import ResourceKind


# 目录名 -> 资源类别 映射（小写）
_DIR_KIND = {
    "ev": ResourceKind.EVENT_CG,
    "bg": ResourceKind.BACKGROUND,
    "background": ResourceKind.BACKGROUND,
    "st": ResourceKind.CHARACTER,
    "stand": ResourceKind.CHARACTER,
    "chara": ResourceKind.CHARACTER,
    "character": ResourceKind.CHARACTER,
    "cgsys": ResourceKind.SYSTEM_UI,
    "system": ResourceKind.SYSTEM_UI,
    "ui": ResourceKind.SYSTEM_UI,
    "thumb": ResourceKind.SYSTEM_UI,
    "thumb_cg": ResourceKind.SYSTEM_UI,
    "thumb_rp": ResourceKind.SYSTEM_UI,
    "tr": ResourceKind.SYSTEM_UI,
    "tip": ResourceKind.SYSTEM_UI,
    "ysbin": ResourceKind.SCRIPT,
    "scenario": ResourceKind.SCRIPT,
    "script": ResourceKind.SCRIPT,
    "voice": ResourceKind.AUDIO,
    "sound": ResourceKind.AUDIO,
    "bgm": ResourceKind.AUDIO,
    "movie": ResourceKind.VIDEO,
    "video": ResourceKind.VIDEO,
}

# 文件扩展名 -> 资源类别
_EXT_KIND = {
    "ogg": ResourceKind.AUDIO,
    "wav": ResourceKind.AUDIO,
    "mp3": ResourceKind.AUDIO,
    "aac": ResourceKind.AUDIO,
    "avi": ResourceKind.VIDEO,
    "mp4": ResourceKind.VIDEO,
    "webm": ResourceKind.VIDEO,
    "mng": ResourceKind.VIDEO,
    "ybn": ResourceKind.SCRIPT,
    "ks": ResourceKind.SCRIPT,
    "scn": ResourceKind.SCRIPT,
    "txt": ResourceKind.SCRIPT,
}

# 文件名前缀 -> 资源类别（作为目录缺失时的补充判断）
_PREFIX_PATTERNS = (
    (re.compile(r"^ev_ere_", re.I), ResourceKind.EVENT_CG),
    (re.compile(r"^cg_ev_", re.I), ResourceKind.EVENT_CG),
    (re.compile(r"^bg_", re.I), ResourceKind.BACKGROUND),
    (re.compile(r"^cg_bg_", re.I), ResourceKind.BACKGROUND),
    (re.compile(r"^\d+_[a-z]+_st_", re.I), ResourceKind.CHARACTER),
    (re.compile(r"^st_", re.I), ResourceKind.CHARACTER),
    (re.compile(r"^cg_st_", re.I), ResourceKind.CHARACTER),
    (re.compile(r"^cgsys_", re.I), ResourceKind.SYSTEM_UI),
)

# 纯色背景
_SOLID_BG = {"black", "red", "white"}

# 图片扩展名（用于把无法归类的图片归入 misc）
_IMAGE_EXT = {"png", "jpg", "jpeg", "bmp", "gif", "psd", "psb", "ycg"}


def classify(path: str) -> ResourceKind:
    """根据归档内路径判断资源类别。

    参数
    ----
    path:
        归档内的完整路径，使用正斜杠，如 ``cg/ev/ev_ere_02_11.png``。
    """
    path = path.replace("\\", "/")
    parts = path.split("/")
    filename = parts[-1]
    dirs = parts[:-1]

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    stem = filename.rsplit(".", 1)[0].lower()

    # 1. 纯色背景
    if stem in _SOLID_BG:
        return ResourceKind.BACKGROUND

    # 2. 目录层级判断（从最深的目录往上匹配）
    for d in reversed(dirs):
        kind = _DIR_KIND.get(d.lower())
        if kind is not None:
            return kind

    # 3. 扩展名判断
    kind = _EXT_KIND.get(ext)
    if kind is not None:
        return kind

    # 4. 文件名前缀判断
    for pat, kind in _PREFIX_PATTERNS:
        if pat.match(filename):
            return kind

    # 5. 图片类归杂项
    if ext in _IMAGE_EXT:
        return ResourceKind.MISC

    return ResourceKind.OTHER


def classify_filename(filename: str, extension: str = "") -> ResourceKind:
    """兼容旧接口：仅按文件名（无目录）分类。"""
    return classify(filename)
