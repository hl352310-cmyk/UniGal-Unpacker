"""``.pimg`` 解码：PSB 容器 -> PNG。

柚子社等 M2 系游戏的图片不是裸 TLG，而是装在 PSB 容器里：
``ev001.pimg`` 里可能有多个资源块（底层 + 差分/表情），每块是一张 TLG。

流程::

    .pimg (PSB v3)
      └─ chunk 表 ──> 每块的载荷
                        ├─ "TLG0.0\\0sds\\x1a" -> SDS 内层 TLG5/TLG6 -> PNG
                        ├─ "TLG5.0\\0raw\\x1a"  -> 直接解码         -> PNG
                        ├─ PNG / JPEG                          -> 原样输出
                        └─ 其他                                 -> 跳过并记录原因

图像解码复用 :mod:`.tlg`，本模块只负责「容器 → 逐块分类」。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from . import psb
from .tlg import TlgDecodeError, TlgImage, _np, decode_tlg, probe_size, to_png_bytes


def _payload_key(payload: bytes) -> bytes:
    """块内容指纹。

    一个文件里同一张图会被多个版本复用（实测 ev112a 的 81 个块只有 24 个
    不同内容，ev116a 的 112 个只有 19 个），按内容去重能省掉大半解码时间。
    """
    import hashlib

    return hashlib.blake2b(payload, digest_size=16).digest()

__all__ = [
    "PimgImage",
    "composite_rgba",
    "describe_layers",
    "PimgLayer",
    "PimgLayout",
    "composite_png",
    "decode_layers",
    "probe_layers",
    "decode_pimg",
    "decode_pimg_all",
    "render_sets",
    "kind_to_ext",
    "sniff_magic",
]

#: 各格式的 magic 前缀
_MAGICS = (
    (b"TLG0.0\x00sds\x1a", "tlg0"),
    (b"TLG5.0\x00raw\x1a", "tlg5"),
    (b"TLG6.0\x00raw\x1a", "tlg6"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"BM", "bmp"),
)

#: 非 TLG 的「成品图」载荷：直接原样输出，只需给对扩展名
_PASSTHROUGH = {"png": ".png", "jpeg": ".jpg", "gif": ".gif", "bmp": ".bmp", "webp": ".webp"}


@dataclass
class PimgImage:
    """解码出的单个图像块。"""

    #: 块序号
    index: int
    #: 块名（PSB 名字表里给的控制点名，常见形式如 ``"Aa"``、``"Bc"``）
    name: str | None
    #: 载荷格式（tlg0/tlg5/tlg6/png/jpeg/unknown）
    kind: str
    #: 载荷字节数
    payload_size: int
    #: 宽高（仅 TLG 解出时已知）
    width: int | None = None
    height: int | None = None
    #: 输出 PNG 字节；失败时为 None
    png: bytes | None = None
    #: 失败原因
    error: str | None = None
    #: 附加信息
    extra: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.png is not None


def sniff_magic(payload: bytes) -> str:
    """识别载荷格式。

    实测差异很大：柚子社是 TLG，ATRI 的 pimg 块里直接装 WebP，
    所以「非 TLG 就是未知」这种判断会误伤大量图片。
    """
    for magic, kind in _MAGICS:
        if payload.startswith(magic):
            return kind
    if payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
        return "webp"
    return "unknown"


def kind_to_ext(kind: str) -> str:
    """载荷类型 -> 输出扩展名。"""
    if kind in _PASSTHROUGH:
        return _PASSTHROUGH[kind]
    return ".png"          # TLG 会解码成 PNG


def decode_pimg(data) -> list[PimgImage]:
    """把 ``.pimg`` 数据解码为若干图像。

    容器解析失败时抛出 :class:`psb.PsbFormatError`；
    单块解码失败只记录在对应 :class:`PimgImage.error`，不中断其他块。
    """
    data = psb.unwrap_shell(data)
    index = psb.parse_psb(data)

    cache: dict[bytes, PimgImage] = {}
    images: list[PimgImage] = []
    for chunk, payload in psb.iter_chunk_bytes(data, index):
        kind = sniff_magic(payload)

        key = _payload_key(payload)
        cached = cache.get(key)
        if cached is not None:
            images.append(
                PimgImage(
                    index=chunk.index,
                    name=chunk.name,
                    kind=cached.kind,
                    payload_size=len(payload),
                    width=cached.width,
                    height=cached.height,
                    png=cached.png,
                    error=cached.error,
                    extra=dict(cached.extra, shared_with=cached.index),
                )
            )
            continue

        img = PimgImage(
            index=chunk.index,
            name=chunk.name,
            kind=kind,
            payload_size=len(payload),
        )

        if kind in _PASSTHROUGH:
            # 已经是成品图，直接原样带走（扩展名由调用方按 kind 决定）
            img.png = payload
            img.extra["passthrough"] = True
        elif kind in ("tlg0", "tlg5", "tlg6"):
            try:
                decoded = decode_tlg(payload)
                img.width = decoded.width
                img.height = decoded.height
                img.png = to_png_bytes(decoded)
            except (TlgDecodeError, ValueError, IndexError) as e:
                img.error = f"{type(e).__name__}: {e}"
        else:
            img.error = f"未知载荷格式: {payload[:8]!r}"

        cache[key] = img
        images.append(img)

    return images


# --------------------------------------------------------------------------
# 分层信息与合成
# --------------------------------------------------------------------------
#: 层对象里各字段的位置（按值在对象中的顺序）。
#:
#: PSB 不保存键名字符串，键 ID 由写入顺序动态分配，所以只能按**位置**取字段。
#: 这套位置是在真实样本上实测出来的（ev113_mm 6 层、ev117a 15 层全部验证：
#: 每层的宽高都与它引用的块尺寸一致）：
#:
#:   0=高  1=块号(块号-偏移=块下标)  2=类型  3=left  4=层序  5=透明度
#:   6=top 7=?  8=?  9=宽
_F_H = 0
_F_CHUNK = 1
_F_TYPE = 2
_F_LEFT = 3
_F_DEPTH = 4
_F_ALPHA = 5
_F_TOP = 6
_F_W = 9

#: 层对象至少要有这么多字段才按上面的布局解释
_MIN_LAYER_FIELDS = 10


def _infer_roles(
    objs: Sequence[tuple[int, ...]],
    chunk_dims: set[tuple[int, int]],
    canvas: tuple[int, int],
) -> dict | None:
    """从数据反推每个字段的角色，而不是死记位置。

    不同封装工具写出的层对象字段顺序可能不同（PSB 不存键名，只能按值判断）。
    这里用「值的形状」认定角色，要求全部层都自洽，否则返回 None 交给固定布局兜底。

    - 宽/高：某一对字段，逐层都能对上某个块的实际尺寸
    - 层序：取值恰好是 ``0..N-1`` 的一个排列
    - 透明度：优先取「全为 255」的常量字段
    - 左/上：剩余字段里能让框落在画布内的那一对；铺满画布的层坐标本就可疑
      （实测存成 (21,5) 这类伪偏移），对它们放宽边界检查
    """
    n = len(objs)
    if n < 2:
        return None
    width = len(objs[0])
    if any(len(o) != width for o in objs):
        return None

    canvas_w, canvas_h = canvas

    # --- 宽高 ---
    best_wh = None
    for hi in range(width):
        for wi in range(width):
            if hi == wi:
                continue
            if all((o[wi], o[hi]) in chunk_dims for o in objs):
                score = sum(o[wi] + o[hi] for o in objs)
                if best_wh is None or score > best_wh[0]:
                    best_wh = (score, wi, hi)
    if best_wh is None:
        return None
    _, wi, hi = best_wh

    # --- 层序 ---
    depth_idx = None
    for idx in range(width):
        if idx in (wi, hi):
            continue
        if sorted(o[idx] for o in objs) == list(range(n)):
            depth_idx = idx
            break

    # --- 透明度：优先「全 255」的常量字段 ---
    alpha_idx = None
    for idx in range(width):
        if idx in (wi, hi, depth_idx):
            continue
        if all(o[idx] == 255 for o in objs):
            alpha_idx = idx
            break

    # --- 左/上：能落在画布内的那一对，取「数值最大」的组合 ---
    taken = {wi, hi, depth_idx, alpha_idx}
    rest = [i for i in range(width) if i not in taken]
    best_pos = None
    for a in rest:
        for b in rest:
            if a == b:
                continue
            ok = True
            for o in objs:
                w, h = o[wi], o[hi]
                if w < canvas_w and not (0 <= o[a] and o[a] + w <= canvas_w):
                    ok = False
                    break
                if h < canvas_h and not (0 <= o[b] and o[b] + h <= canvas_h):
                    ok = False
                    break
            if not ok:
                continue
            score = sum(o[a] + o[b] for o in objs)
            if best_pos is None or score > best_pos[0]:
                best_pos = (score, a, b)
    if best_pos is None:
        return None

    return {
        "w": wi,
        "h": hi,
        "depth": depth_idx,
        "alpha": alpha_idx,
        "left": best_pos[1],
        "top": best_pos[2],
    }


@dataclass
class PimgLayer:
    """一个图层：一块图像 + 它在画布上的位置。

    ``image`` 可以为 None——只探测几何（不解码像素）时用，
    这样兼容性校验不必把几十张 1080p 全解一遍。
    """

    index: int
    chunk_name: str | None = None
    left: int = 0
    top: int = 0
    width: int = 0
    height: int = 0
    opacity: int = 255
    depth: int = 0
    layer_type: int = 0
    image: TlgImage | None = None
    raw: tuple = ()

    def __post_init__(self) -> None:
        if self.image is not None and not self.width:
            self.width = self.image.width
            self.height = self.image.height


@dataclass
class PimgLayout:
    """整张图的图层结构。"""

    width: int
    height: int
    layers: list[PimgLayer] = field(default_factory=list)

    def sets(self) -> dict[str, list[PimgLayer]]:
        """把图层切成若干「版本」，每个版本能独立合成一张完整图。

        切分依据是**层序 + 满画布底图**：一个文件里可能有多张 CG 的不同版本
        （差分/分辨率），每张都以一层铺满画布的底图收尾，按层序升序排列。
        所以「遇到满画布层就结束当前版本」即可正确切分。

        早期版本按块名首字母分组，遇到中文块名（如「背」）或非字母命名就会
        把底图和差分拆到不同组，合成出半张图——已废弃。

        组名取该版本底图的块名，便于对照散图。
        """
        ordered = sorted(self.layers, key=lambda L: (L.depth, L.index))
        groups: dict[str, list[PimgLayer]] = {}
        current: list[PimgLayer] = []
        seq = 0
        for layer in ordered:
            current.append(layer)
            if layer.width >= self.width and layer.height >= self.height:
                name = layer.chunk_name or f"set{seq}"
                groups[name] = current
                current = []
                seq += 1
        if current:
            # 尾部没有满画布底图：仍单独成组，交给上层决定如何呈现
            groups[f"set{seq}"] = current

        for items in groups.values():
            items.sort(key=lambda L: (-L.depth, L.index))
        return groups


def _find_layers(data, chunks: Sequence[tuple[str, int, int]]) -> PimgLayout | None:
    """从值树里还原图层结构；结构不符时返回 None（退化为逐块输出）。"""
    try:
        tree, spans = psb.parse_tree(data, with_spans=True)
    except psb.PsbFormatError:
        return None

    # 根节点里那段 bytes 是「层对象偏移表」，其结束位置就是层对象区起点
    blob_key = next((k for k, v in tree.items() if isinstance(v, bytes)), None)
    if blob_key is None:
        return None
    blob = tree[blob_key]
    if not blob or blob_key not in spans:
        return None

    tree_base = psb.read_header(data).field("entries_table")
    layer_base = tree_base + spans[blob_key][1]

    count = sum(1 for k in tree if isinstance(tree[k], int) and 0 <= tree[k] < len(blob))
    if count == 0 or len(blob) % count:
        return None
    stride = len(blob) // count

    offsets = [
        int.from_bytes(blob[i * stride:(i + 1) * stride], "little")
        for i in range(count)
    ]

    # 画布尺寸：根节点里最大的两个整数（宽 > 高）
    ints = sorted((v for v in tree.values() if isinstance(v, int)), reverse=True)
    canvas_w, canvas_h = (ints[0], ints[1]) if len(ints) >= 2 else (0, 0)

    # 尺寸 -> 候选块下标。多数情况下尺寸唯一，直接就能定块；
    # 只有同尺寸多块（如 A/B 两个版本的同一层）时才需要块号帮忙消歧。
    by_size: dict[tuple[int, int], list[int]] = {}
    for i, (_, cw, chh) in enumerate(chunks):
        by_size.setdefault((cw, chh), []).append(i)

    raw_objs = []
    for off in offsets:
        try:
            obj = psb.parse_value_at(data, layer_base + off)
        except psb.PsbFormatError:
            return None
        vals = list(obj.values())
        if len(vals) < _MIN_LAYER_FIELDS or not all(isinstance(v, int) for v in vals):
            return None
        raw_objs.append(tuple(vals))

    # 层与块的对应关系：**块下标 = 块总数 - 1 - 层序号**。
    #
    # 三个真实文件都成立（ev113_mm 6 层、ev117a 15 层、ev112a 81 层）：
    # 块是按「版本倒序 + 组内字母倒序」存的，而层对象按正序排列，两边正好相反。
    #
    # 曾经用层里的「块号」字段换算（块号 - 常数），但块号会跳号
    # （ev112a 从 75 直接跳到 73），据此定位会把相邻层的图贴错。
    total_chunks = len(chunks)
    used: set[int] = set()
    layers: list[PimgLayer] = []

    # 优先从数据反推字段角色；推不出来再退回实测的固定布局
    roles = _infer_roles(
        raw_objs,
        {(cw, chh) for _, cw, chh in chunks},
        (canvas_w or 0, canvas_h or 0),
    )
    if roles is not None:
        w_i, h_i = roles["w"], roles["h"]
        depth_i = roles["depth"] if roles["depth"] is not None else _F_DEPTH
        alpha_i = roles["alpha"] if roles["alpha"] is not None else _F_ALPHA
        left_i, top_i = roles["left"], roles["top"]
    else:
        w_i, h_i = _F_W, _F_H
        depth_i, alpha_i = _F_DEPTH, _F_ALPHA
        left_i, top_i = _F_LEFT, _F_TOP

    for i, vals in enumerate(raw_objs):
        want = (vals[w_i], vals[h_i])
        idx = total_chunks - 1 - i

        ok = (
            0 <= idx < total_chunks
            and idx not in used
            and (chunks[idx][1], chunks[idx][2]) == want
        )
        if not ok:
            # 兜底：同尺寸且尚未使用的块里，挑离「倒序期望位置」最近的那个
            spare = [c for c in by_size.get(want, []) if c not in used]
            if not spare:
                continue
            idx = min(spare, key=lambda c: abs(c - (total_chunks - 1 - i)))

        used.add(idx)
        name, cw, chh = chunks[idx]
        layers.append(
            PimgLayer(
                index=i,
                width=cw,
                height=chh,
                chunk_name=name,
                left=vals[left_i],
                top=vals[top_i],
                opacity=vals[alpha_i],
                depth=vals[depth_i],
                layer_type=vals[_F_TYPE] if _F_TYPE < len(vals) else 0,
                raw=vals,
            )
        )

    # 只有一层时没有「合成」可言，输出散图就够了；
    # 也避免把单图封包里那段凑巧像层对象的字节误当成分层信息。
    if len(layers) < 2:
        return None

    if not canvas_w or not canvas_h:
        canvas_w = max(L.left + L.width for L in layers)
        canvas_h = max(L.top + L.height for L in layers)

    # 全尺寸层（背景）的坐标实测是 (21,5) 这类小偏移，但图内容其实从 (0,0) 开始；
    # 按坐标贴会让整张图错位 21px，因此对「铺满画布」的层强制归零。
    for L in layers:
        if L.width >= canvas_w and L.height >= canvas_h:
            L.left = 0
            L.top = 0

    return PimgLayout(width=canvas_w, height=canvas_h, layers=layers)


def decode_pimg_all(data) -> tuple[list["PimgImage"], "PimgLayout | None"]:
    """一次解码，同时给出「逐块图像」与「分层结构」。

    解包流程既要写散图又要合成。分别调用 decode_pimg / decode_layers 会把
    同一批图解码两遍（且各自持有一份缓存）；这里共用一次结果：
    内容相同的块只解一次，PNG 也只编码一次。
    """
    data = psb.unwrap_shell(data)
    index = psb.parse_psb(data)
    layout = probe_layers(data)

    images: list[PimgImage] = []
    cache: dict[bytes, tuple[TlgImage, bytes]] = {}
    tlg_by_chunk: dict[int, TlgImage] = {}

    for chunk, payload in psb.iter_chunk_bytes(data, index):
        kind = sniff_magic(payload)
        key = _payload_key(payload)

        hit = cache.get(key)
        if hit is not None:
            tlg, png = hit
            images.append(
                PimgImage(
                    index=chunk.index,
                    name=chunk.name,
                    kind=kind,
                    payload_size=len(payload),
                    width=tlg.width,
                    height=tlg.height,
                    png=png,
                    extra={"shared_with": chunk.index},
                )
            )
            tlg_by_chunk[chunk.index] = tlg
            continue

        img = PimgImage(
            index=chunk.index, name=chunk.name, kind=kind, payload_size=len(payload)
        )
        if kind in _PASSTHROUGH:
            img.png = payload
            img.extra["passthrough"] = True
        elif kind in ("tlg0", "tlg5", "tlg6"):
            try:
                tlg = decode_tlg(payload)
                img.width, img.height = tlg.width, tlg.height
                img.png = to_png_bytes(tlg)
                cache[key] = (tlg, img.png)
                tlg_by_chunk[chunk.index] = tlg
            except (TlgDecodeError, ValueError, IndexError) as e:
                img.error = f"{type(e).__name__}: {e}"
        else:
            img.error = f"未知载荷格式: {payload[:8]!r}"

        images.append(img)

    # 把解码结果挂到图层（块名 + 尺寸双匹配，同版本内不会歧义）
    if layout is not None:
        candidates: dict[tuple[str | None, int, int], TlgImage] = {}
        for ci, tlg in tlg_by_chunk.items():
            name = index.chunks[ci].name
            candidates[(name, tlg.width, tlg.height)] = tlg
        for layer in layout.layers:
            hit_tlg = candidates.get((layer.chunk_name, layer.width, layer.height))
            if hit_tlg is not None:
                layer.image = hit_tlg

    return images, layout


def probe_layers(data) -> PimgLayout | None:
    """只解析几何，不解码像素（快）。无分层信息时返回 None。"""
    data = psb.unwrap_shell(data)
    index = psb.parse_psb(data)
    meta: list[tuple[str, int, int]] = []
    for chunk, payload in psb.iter_chunk_bytes(data, index):
        size = probe_size(payload)
        if size is None:
            continue
        meta.append((chunk.name or f"#{chunk.index}", size[0], size[1]))
    if not meta:
        return None
    return _find_layers(data, meta)


def decode_layers(data) -> PimgLayout | None:
    """解析图层结构并解码每层像素。无分层信息时返回 None。"""
    data = psb.unwrap_shell(data)
    layout = probe_layers(data)
    if layout is None:
        return None

    index = psb.parse_psb(data)
    by_index: dict[int, TlgImage] = {}
    cache: dict[bytes, TlgImage] = {}
    for chunk, payload in psb.iter_chunk_bytes(data, index):
        key = _payload_key(payload)
        hit = cache.get(key)
        if hit is not None:
            by_index[chunk.index] = hit
            continue
        try:
            img = decode_tlg(payload)
        except (TlgDecodeError, ValueError, IndexError):
            continue
        cache[key] = img
        by_index[chunk.index] = img

    # 层里没有保存块下标，用「名字 + 尺寸」反查（同名同尺寸只在同版本内出现）
    for layer in layout.layers:
        for chunk in index.chunks:
            im = by_index.get(chunk.index)
            if im is None or chunk.name != layer.chunk_name:
                continue
            if (im.width, im.height) == (layer.width, layer.height):
                layer.image = im
                break
    return layout


def _blend_into_py(canvas: bytearray, cw: int, ch: int, layer: PimgLayer) -> None:
    """纯 Python 逐像素混合（参考实现）。"""
    src = layer.image.pixels
    lw, lh = layer.image.width, layer.image.height
    left, top = layer.left, layer.top
    op = max(0, min(255, layer.opacity))

    y0 = max(0, -top)
    y1 = min(lh, ch - top)
    x0 = max(0, -left)
    x1 = min(lw, cw - left)
    if y0 >= y1 or x0 >= x1:
        return

    for y in range(y0, y1):
        si = (y * lw + x0) * 4
        di = ((top + y) * cw + left + x0) * 4
        for _ in range(x0, x1):
            a = src[si + 3]
            if a:
                if op != 255:
                    a = a * op // 255
                if a:
                    ia = 255 - a
                    if a == 255:
                        canvas[di] = src[si]
                        canvas[di + 1] = src[si + 1]
                        canvas[di + 2] = src[si + 2]
                        canvas[di + 3] = 255
                    else:
                        canvas[di] = (src[si] * a + canvas[di] * ia) // 255
                        canvas[di + 1] = (src[si + 1] * a + canvas[di + 1] * ia) // 255
                        canvas[di + 2] = (src[si + 2] * a + canvas[di + 2] * ia) // 255
                        canvas[di + 3] = min(255, a + canvas[di + 3] * ia // 255)
            si += 4
            di += 4


def _blend_into(canvas: bytearray, cw: int, ch: int, layer: PimgLayer) -> None:
    """把一层按 alpha 混合到画布上（源覆盖）。

    有 numpy 时整块向量化（1080p 一层从 ~0.8s 降到几十毫秒）；
    没有 numpy 退回逐像素实现，两者结果逐像素一致（用整数运算保证）。
    """
    if layer.image is None:
        return
    try:
        import numpy as np
    except ImportError:
        _blend_into_py(canvas, cw, ch, layer)
        return

    lw, lh = layer.image.width, layer.image.height
    left, top = layer.left, layer.top
    op = max(0, min(255, layer.opacity))

    y0 = max(0, -top)
    y1 = min(lh, ch - top)
    x0 = max(0, -left)
    x1 = min(lw, cw - left)
    if y0 >= y1 or x0 >= x1:
        return

    src = np.frombuffer(layer.image.pixels, dtype=np.uint8).reshape(lh, lw, 4)
    src = src[y0:y1, x0:x1]

    dst = np.frombuffer(canvas, dtype=np.uint8).reshape(ch, cw, 4)
    tx0, ty0 = left + x0, top + y0
    region = dst[ty0:ty0 + (y1 - y0), tx0:tx0 + (x1 - x0)]

    a = src[..., 3:4].astype(np.uint32)
    if op != 255:
        a = a * op // 255

    ia = 255 - a
    rgb = (src[..., :3].astype(np.uint32) * a + region[..., :3].astype(np.uint32) * ia) // 255
    alpha = np.minimum(255, a + region[..., 3:4].astype(np.uint32) * ia // 255)

    region[..., :3] = rgb.astype(np.uint8)
    region[..., 3:4] = alpha.astype(np.uint8)


def _draw_box(canvas: bytearray, cw: int, ch: int, layer: PimgLayer, thickness: int = 2) -> None:
    """在画布上沿图层包围盒画红框（debug 用）。"""
    x0, y0 = layer.left, layer.top
    x1, y1 = x0 + layer.width - 1, y0 + layer.height - 1
    for t in range(thickness):
        for x in range(max(0, x0), min(cw, x1 + 1)):
            for y in (y0 + t, y1 - t):
                if 0 <= y < ch:
                    i = (y * cw + x) * 4
                    canvas[i:i + 4] = b"\xff\x00\x00\xff"
        for y in range(max(0, y0), min(ch, y1 + 1)):
            for x in (x0 + t, x1 - t):
                if 0 <= x < cw:
                    i = (y * cw + x) * 4
                    canvas[i:i + 4] = b"\xff\x00\x00\xff"


def _is_opaque(layer: PimgLayer) -> bool:
    """判断一层是否完全不透明（alpha 全 255）。"""
    if layer.image is None:
        return False
    px = layer.image.pixels
    if _np is not None:
        return bool((_np.frombuffer(px, dtype=_np.uint8)[3::4] == 255).all())
    return all(px[i] == 255 for i in range(3, len(px), 4))


def composite_rgba(
    layout: PimgLayout, layers: Sequence[PimgLayer] | None = None
) -> tuple[int, int, bytearray]:
    """按层序合成，返回 ``(宽, 高, RGBA 缓冲)``。"""
    items = list(layers if layers is not None else layout.layers)
    # 从后往前画：depth 大的先落到底层
    items.sort(key=lambda L: (-L.depth, L.index))

    cw, ch = layout.width, layout.height
    canvas = bytearray(cw * ch * 4)

    # 快路径：最底层若是不透明的满画布图，直接整块拷贝，省掉一次全画布混合
    rest = items
    if items:
        base = items[0]
        if (
            base.image is not None
            and base.left == 0
            and base.top == 0
            and base.width >= cw
            and base.height >= ch
            and _is_opaque(base)
        ):
            canvas[:] = base.image.pixels[: cw * ch * 4]
            rest = items[1:]

    for layer in rest:
        _blend_into(canvas, cw, ch, layer)
    return cw, ch, canvas


def composite_png(
    layout: PimgLayout,
    layers: Sequence[PimgLayer] | None = None,
    *,
    boxes: bool = False,
) -> bytes:
    """把图层按顺序合成为 PNG 字节。

    ``boxes=True`` 时在每层包围盒上画红框，用于肉眼定位「哪一块贴错了」。
    """
    items = list(layers if layers is not None else layout.layers)
    width, height, canvas = composite_rgba(layout, items)
    if boxes:
        for layer in sorted(items, key=lambda L: (L.depth, L.index)):
            _draw_box(canvas, width, height, layer)
    return to_png_bytes(TlgImage(width=width, height=height, pixels=bytes(canvas)))


def describe_layers(layout: PimgLayout) -> list[dict]:
    """把图层信息整理成可打印/可序列化的表格数据（debug 用）。"""
    rows = []
    for group_name, items in layout.sets().items():
        # 绘制顺序是 -depth，这里按该顺序给出，方便对照叠加结果
        for draw_order, L in enumerate(items):
            rows.append(
                {
                    "set": group_name,
                    "draw_order": draw_order,
                    "index": L.index,
                    "chunk": L.chunk_name,
                    "size": [L.width, L.height],
                    "left": L.left,
                    "top": L.top,
                    "depth": L.depth,
                    "opacity": L.opacity,
                    "type": L.layer_type,
                }
            )
    return rows


def render_sets(layout: PimgLayout) -> dict[str, bytes]:
    """按分组各合成一张 PNG，返回 ``{组名: png 字节}``。"""
    return {name: composite_png(layout, items) for name, items in layout.sets().items()}
