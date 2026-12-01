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
from .tlg import TlgDecodeError, TlgImage, decode_tlg, to_png_bytes

__all__ = [
    "PimgImage",
    "composite_rgba",
    "describe_layers",
    "PimgLayer",
    "PimgLayout",
    "composite_png",
    "decode_layers",
    "decode_pimg",
    "render_sets",
    "sniff_magic",
]

#: 各格式的 magic 前缀
_MAGICS = (
    (b"TLG0.0\x00sds\x1a", "tlg0"),
    (b"TLG5.0\x00raw\x1a", "tlg5"),
    (b"TLG6.0\x00raw\x1a", "tlg6"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
)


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
    """识别载荷格式。"""
    for magic, kind in _MAGICS:
        if payload.startswith(magic):
            return kind
    return "unknown"


def decode_pimg(data) -> list[PimgImage]:
    """把 ``.pimg`` 数据解码为若干图像。

    容器解析失败时抛出 :class:`psb.PsbFormatError`；
    单块解码失败只记录在对应 :class:`PimgImage.error`，不中断其他块。
    """
    index = psb.parse_psb(data)

    images: list[PimgImage] = []
    for chunk, payload in psb.iter_chunk_bytes(data, index):
        kind = sniff_magic(payload)
        img = PimgImage(
            index=chunk.index,
            name=chunk.name,
            kind=kind,
            payload_size=len(payload),
        )

        if kind in ("png", "jpeg"):
            # 已经是成品图，直接原样带走（扩展名由调用方决定）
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


@dataclass
class PimgLayer:
    """一个图层：一块图像 + 它在画布上的位置。"""

    index: int
    image: TlgImage
    chunk_name: str | None = None
    left: int = 0
    top: int = 0
    opacity: int = 255
    depth: int = 0
    layer_type: int = 0
    raw: tuple = ()

    @property
    def width(self) -> int:
        return self.image.width

    @property
    def height(self) -> int:
        return self.image.height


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


def _find_layers(data, chunks: Sequence[tuple[str, TlgImage]]) -> PimgLayout | None:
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
    for i, (_, im) in enumerate(chunks):
        by_size.setdefault((im.width, im.height), []).append(i)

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

    for i, vals in enumerate(raw_objs):
        want = (vals[_F_W], vals[_F_H])
        idx = total_chunks - 1 - i

        ok = (
            0 <= idx < total_chunks
            and idx not in used
            and (chunks[idx][1].width, chunks[idx][1].height) == want
        )
        if not ok:
            # 兜底：同尺寸且尚未使用的块里，挑离「倒序期望位置」最近的那个
            spare = [c for c in by_size.get(want, []) if c not in used]
            if not spare:
                continue
            idx = min(spare, key=lambda c: abs(c - (total_chunks - 1 - i)))

        used.add(idx)
        name, image = chunks[idx]
        layers.append(
            PimgLayer(
                index=i,
                image=image,
                chunk_name=name,
                left=vals[_F_LEFT],
                top=vals[_F_TOP],
                opacity=vals[_F_ALPHA],
                depth=vals[_F_DEPTH],
                layer_type=vals[_F_TYPE],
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


def decode_layers(data) -> PimgLayout | None:
    """解析出图层结构（含坐标/层序/透明度）。无分层信息时返回 None。"""
    index = psb.parse_psb(data)
    chunks: list[tuple[str, TlgImage]] = []
    for chunk, payload in psb.iter_chunk_bytes(data, index):
        try:
            chunks.append((chunk.name or f"#{chunk.index}", decode_tlg(payload)))
        except (TlgDecodeError, ValueError, IndexError):
            continue
    if not chunks:
        return None
    return _find_layers(data, chunks)


def _blend_into(canvas: bytearray, cw: int, ch: int, layer: PimgLayer) -> None:
    """把一层按 alpha 混合到画布上（源覆盖）。"""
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


def composite_rgba(
    layout: PimgLayout, layers: Sequence[PimgLayer] | None = None
) -> tuple[int, int, bytearray]:
    """按层序合成，返回 ``(宽, 高, RGBA 缓冲)``。"""
    items = list(layers if layers is not None else layout.layers)
    # 从后往前画：depth 大的先落到底层
    items.sort(key=lambda L: (-L.depth, L.index))
    canvas = bytearray(layout.width * layout.height * 4)
    for layer in items:
        _blend_into(canvas, layout.width, layout.height, layer)
    return layout.width, layout.height, canvas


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
