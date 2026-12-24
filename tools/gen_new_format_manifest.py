r"""为 2026-12-02 新增的 5 个格式生成回归清单（只存校验值，不含素材）。

覆盖：KIF(`.int`) / OVK(`.ovk`) / OWP(`.owp`) / LAC0(`.pak` 子集) /
G00(`.g00`/`.g01` 抽样)。

每个样本记录：
* 路径、大小、SHA256（身份标识）
* 解析出的条目数 + 前 8 条元数据（索引层回归）
* 解码后载荷的抽样 SHA256（内容层回归）——仅对单文件/小样本

为避免清单爆炸，g00/g01 按目录步长抽样（每种最多 MAX_SAMPLES）。
清单只含 hash 与元数据，不含任何游戏素材。

用法::

    python tools/gen_new_format_manifest.py "$UNIGAL_SAMPLE_ROOT" \
        tests/data/new_format_manifest.json
    python tools/gen_new_format_manifest.py "$UNIGAL_SAMPLE_ROOT" -  # 输出到 stdout

脱敏：设 ``UNIGAL_MANIFEST_ROOT_HINT='$UNIGAL_SAMPLE_ROOT'`` 时
``root_hint`` 只写环境变量占位符，不写本机绝对路径。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unigal import default_registry  # noqa: E402
from unigal.engines.g00 import g00  # noqa: E402
from unigal.engines.kif import kif  # noqa: E402
from unigal.engines.lac import lac  # noqa: E402
from unigal.engines.ovk import ovk  # noqa: E402
from unigal.engines.owp import owp  # noqa: E402

CHUNK = 1024 * 1024
MAX_SAMPLES = 40
SAMPLE_ENTRIES = 8


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_record(path: Path, root: Path) -> dict | None:
    """按扩展名选解析器，返回校验记录。"""
    ext = path.suffix.lower()
    rel = path.relative_to(root).as_posix()
    size = path.stat().st_size
    # 超过 256MB 的归档只记身份与索引，不读全文件算 payload hash
    # （image.int 2.8GB，全读会爆内存且极慢）
    rec: dict = {"path": rel, "size": size}
    if size > 256 * 1024 * 1024:
        # 仅记录路径与大小；调用方按路径定位即可，避免读 2.8GB
        rec["skipped_large"] = True
        return rec
    rec["sha256"] = file_sha256(path)

    try:
        raw = path.read_bytes()
    except OSError as e:
        rec["error"] = f"read: {e}"
        return rec


    try:
        if ext == ".int":
            arc = kif.parse_kif(raw, verify=False)
            rec["entry_count"] = len(arc.entries)
            rec["sample_entries"] = [
                [e.name, e.size] for e in arc.entries[:SAMPLE_ENTRIES]
            ]
            rec["payload_sha256"] = [
                digest(kif.extract(raw, e, arc)) for e in arc.entries[:3]
            ]
        elif ext == ".ovk":
            arc = ovk.parse_ovk(raw, path.stem)
            rec["entry_count"] = len(arc.entries)
            rec["sample_entries"] = [
                [e.name, e.size] for e in arc.entries[:SAMPLE_ENTRIES]
            ]
            rec["payload_sha256"] = [
                digest(ovk.extract(raw, e)) for e in arc.entries[:3]
            ]
        elif ext == ".owp":
            dec = owp.decode(raw)
            rec["decoded_size"] = len(dec)
            rec["decoded_sha256"] = digest(dec)
        elif ext == ".pak":
            if not lac.is_lac(raw):
                return None  # 白色相簿2 之外可能有其他 .pak
            arc = lac.parse_lac(raw)
            rec["entry_count"] = len(arc.entries)
            rec["sample_entries"] = [
                [e.name, e.size] for e in arc.entries[:SAMPLE_ENTRIES]
            ]
        elif ext in (".g00", ".g01"):
            if not g00.is_g00(raw):
                return None
            png = g00.decode_g00(raw)
            rec["decoded_size"] = len(png)
            rec["decoded_sha256"] = digest(png)
        else:
            return None
    except Exception as e:
        rec["error"] = f"{type(e).__name__}: {e}"
    return rec


def sample_paths(paths: list[Path], *, ext: str) -> list[Path]:
    """g00/g01 数量巨大按步长抽样；.pak 需全量才能捞到 LAC0 子集。"""
    if ext == ".pak" or len(paths) <= MAX_SAMPLES:
        return sorted(paths)
    step = len(paths) // MAX_SAMPLES
    return sorted(paths)[::step][:MAX_SAMPLES]


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print(__doc__)
        return 2
    root = Path(argv[1])
    output = Path(argv[2]) if argv[2] != "-" else None

    registry = default_registry()
    supported = {ext for a in registry.all() for ext in a.extensions}
    targets = {".int", ".ovk", ".owp", ".pak", ".g00", ".g01"} & supported

    by_ext: dict[str, list[Path]] = defaultdict(list)
    for p in root.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in targets:
            continue
        if "Unpack_Output" in p.parts:
            continue
        by_ext[p.suffix.lower()].append(p)

    records = []
    for ext in sorted(targets):
        paths = sample_paths(by_ext[ext], ext=ext)
        print(f"[{ext}] {len(by_ext[ext])} 个文件，采样 {len(paths)}", flush=True)
        for p in paths:
            rec = parse_record(p, root)
            if rec is not None:
                rec["format"] = ext.lstrip(".")
                records.append(rec)

    manifest = {
        "description": "new-format regression manifest (hashes only, no copyrighted data)",
        "root_hint": os.environ.get("UNIGAL_MANIFEST_ROOT_HINT") or str(root),
        "count": len(records),
        "records": records,
    }
    text = json.dumps(manifest, ensure_ascii=False, indent=1)
    if output is None:
        print(text)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
        print(f"已写入 {output}: {len(records)} 条记录")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
