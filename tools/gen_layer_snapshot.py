r"""从真实 pimg 样本生成图层结构快照（不含任何版权素材）。

只记录 ``probe_layers()`` 解析出的几何元数据（坐标/尺寸/层序/透明度/分组），
以及每个文件的 size / SHA256 作为身份标识。不复制、不输出图像像素。

用法::

    python tools/gen_layer_snapshot.py \
        "$UNIGAL_SAMPLE_ROOT_PIMG" \
        tests/data/layer_snapshot.json

脱敏：设 ``UNIGAL_MANIFEST_SOURCE_HINT='$UNIGAL_SAMPLE_ROOT_PIMG'`` 时
``source_hint`` 只写环境变量占位符，不写本机绝对路径。

测试端用 ``tests/test_layer_snapshot.py`` 回放：重新解析同一批文件，
比对图层表与 hash，任何解析行为变化都会被发现。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unigal.engines.kirikiri import pimg as pimg_mod  # noqa: E402


def snapshot_one(path: Path) -> dict:
    data = path.read_bytes()
    layout = pimg_mod.probe_layers(data)
    entry: dict = {
        "name": path.name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    if layout is None:
        entry["layers"] = None
        entry["sets"] = {}
        return entry

    rows = pimg_mod.describe_layers(layout)
    entry["canvas"] = [layout.width, layout.height]
    entry["layers"] = rows
    entry["sets"] = {
        name: [L.chunk_name for L in items]
        for name, items in layout.sets().items()
    }
    return entry


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    sample_dir = Path(argv[1])
    output = Path(argv[2])

    files = sorted(sample_dir.glob("*.pimg"))
    if not files:
        print(f"没有找到 pimg: {sample_dir}", file=sys.stderr)
        return 1

    entries = []
    for f in files:
        try:
            entries.append(snapshot_one(f))
        except Exception as e:
            print(f"跳过 {f.name}: {e}", file=sys.stderr)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "description": "pimg layer geometry snapshot (no image pixels)",
                "source_hint": (
                    os.environ.get("UNIGAL_MANIFEST_SOURCE_HINT")
                    or str(sample_dir)
                ),
                "count": len(entries),
                "entries": entries,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )

    with_layers = sum(1 for e in entries if e.get("layers"))
    print(f"已写入 {output}: {len(entries)} 个文件，{with_layers} 个有分层信息")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
