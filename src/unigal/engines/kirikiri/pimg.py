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

from . import psb
from .tlg import TlgDecodeError, decode_tlg, to_png_bytes

__all__ = ["PimgImage", "decode_pimg", "sniff_magic"]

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
