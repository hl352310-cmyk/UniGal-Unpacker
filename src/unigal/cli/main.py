"""命令行入口。

子命令
------
``unigal unpack``
    解包一个或多个归档文件。

``unigal scan``
    扫描目录或压缩包，自动识别其中所有封包并批量解包，按类型分类输出。

``unigal list-engines``
    列出已注册的引擎及其能力。

``unigal detect``
    只做引擎识别，不解包（适合先摸清目录里有什么）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from unigal import __version__, default_registry
from unigal.core.keys import load_key_file, prepare_key_file  # noqa: F401  (兼容旧引用)
from unigal.core.orchestrator import Orchestrator, UnpackerError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unigal",
        description="UniGal-Unpacker - 跨引擎视觉小说解包编排器",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # -- unpack --------------------------------------------------------
    p_unpack = sub.add_parser("unpack", help="解包归档文件")
    p_unpack.add_argument("archive", nargs="+", help="归档文件路径（可多个）")
    p_unpack.add_argument("-o", "--output", help="输出目录（多归档时为父目录）")
    p_unpack.add_argument(
        "--no-classify", action="store_true", help="不进行资源分类"
    )
    p_unpack.add_argument(
        "--engine",
        help="强制指定引擎 id（如 kirikiri），跳过自动识别",
    )
    p_unpack.add_argument(
        "--key-file",
        help="密钥材料：Cxdec 密钥块（4096 字节或 xp3filter.tjs），"
             "或 HXV4 的 drip_program.json",
    )
    p_unpack.add_argument(
        "--report", action="store_true", help="在输出目录写入 JSON 解包报告"
    )
    p_unpack.add_argument(
        "--only",
        action="append",
        metavar="PATTERN",
        help="只解包匹配的文件（通配符或子串，可多次指定）",
    )
    p_unpack.add_argument(
        "--exclude",
        action="append",
        metavar="PATTERN",
        help="跳过匹配的文件（可多次指定）",
    )
    p_unpack.add_argument(
        "--debug-layers",
        action="store_true",
        dest="debug_layers",
        help="输出分层明细（坐标/尺寸/层序），并写 <名>_layers.json",
    )
    p_unpack.add_argument(
        "--debug-boxes",
        action="store_true",
        dest="debug_boxes",
        help="在合成图上给每个图层画红框，便于定位贴错的零件",
    )
    p_unpack.add_argument(
        "--json", action="store_true", help="以 JSON 输出结果（便于脚本处理）"
    )

    # -- list ----------------------------------------------------------
    p_list_entries = sub.add_parser("list", help="只列出归档内文件，不解包")
    p_list_entries.add_argument("archive", help="归档文件路径")
    p_list_entries.add_argument("--engine", help="强制指定引擎 id")
    p_list_entries.add_argument("--key-file", help="密钥块文件")
    p_list_entries.add_argument(
        "--grep", help="只显示路径包含该子串的条目（不区分大小写）"
    )
    p_list_entries.add_argument(
        "--only",
        action="append",
        metavar="PATTERN",
        help="只显示匹配的条目（通配符或子串，可多次指定）",
    )
    p_list_entries.add_argument(
        "--exclude",
        action="append",
        metavar="PATTERN",
        help="排除匹配的条目（可多次指定）",
    )
    p_list_entries.add_argument(
        "--limit", type=int, default=0, help="最多显示多少条（0 = 不限）"
    )
    p_list_entries.add_argument("--json", action="store_true", help="以 JSON 输出")

    # -- scan ----------------------------------------------------------
    p_scan = sub.add_parser(
        "scan", help="扫描目录或压缩包，自动识别并批量解包所有封包"
    )
    p_scan.add_argument(
        "source", help="目录、单个封包，或 .zip/.rar/.7z 压缩包"
    )
    p_scan.add_argument("-o", "--output", help="输出目录（默认 <source>_unpacked）")
    p_scan.add_argument(
        "--flat", action="store_true",
        help="不按类型分目录，保留包内原始路径结构",
    )
    p_scan.add_argument(
        "--no-recursive", action="store_true", help="只扫描顶层，不递归子目录"
    )
    p_scan.add_argument(
        "--key-file", help="密钥材料（Cxdec 密钥块 / drip_program.json）"
    )
    p_scan.add_argument(
        "--only", action="append", metavar="PATTERN",
        help="只解包匹配的文件（可多次指定）",
    )
    p_scan.add_argument(
        "--exclude", action="append", metavar="PATTERN",
        help="跳过匹配的文件（可多次指定）",
    )
    p_scan.add_argument(
        "--max-size", type=float, default=10.0, metavar="GB",
        help="压缩包解压总量上限，单位 GB；0 表示不限制（默认 10）",
    )
    p_scan.add_argument(
        "--group-threshold", type=int, default=300, metavar="N",
        help="单个分类目录最多放多少个文件，超出则按文件名前缀细分（默认 300）",
    )
    p_scan.add_argument("--json", action="store_true", help="以 JSON 输出结果")

    # -- list-engines --------------------------------------------------
    sub.add_parser("list-engines", help="列出已注册的引擎")

    # -- detect --------------------------------------------------------
    p_detect = sub.add_parser("detect", help="只识别归档所属引擎，不解包")
    p_detect.add_argument("path", nargs="+", help="归档文件或目录")
    p_detect.add_argument(
        "--depth", type=int, default=2, help="递归目录时的最大深度（默认 2）"
    )
    p_detect.add_argument(
        "--limit-scan",
        type=int,
        default=20000,
        dest="limit_scan",
        help="递归扫描的文件数上限（默认 20000，防止误扫大目录）",
    )
    p_detect.add_argument(
        "--json", action="store_true", help="以 JSON 输出结果"
    )

    return parser


def cmd_scan(args: argparse.Namespace) -> int:
    from unigal.core.batch import scan_unpack
    from unigal.core.container import (
        ContainerError,
        detect_container_format,
        rar_backend_available,
    )

    source = Path(args.source)
    if not source.exists():
        print(f"[错误] 路径不存在: {source}", file=sys.stderr)
        return 2
    if detect_container_format(source) == "rar" and not rar_backend_available():
        print(
            "[错误] 解压 RAR 需要系统安装 unrar / unar / bsdtar 工具。"
            "ZIP 和 7z 可直接处理。",
            file=sys.stderr,
        )
        return 2

    output = args.output or source.with_name(f"{source.stem}_unpacked")
    key = None
    if args.key_file:
        try:
            key = prepare_key_file(args.key_file)
        except (OSError, ValueError) as e:
            print(f"[错误] 无法读取密钥块: {e}", file=sys.stderr)
            return 2

    if not args.json:
        print(f"扫描: {source}")
        print(f"输出: {output}")
        print(f"模式: {'原始结构' if args.flat else '按类型分类'}")
        print()

    def on_progress(done: int, total: int, name: str) -> None:
        if not args.json:
            print(f"  [{done}/{total}] {name}")

    try:
        rep = scan_unpack(
            source, output, default_registry(),
            organize_by_kind=not args.flat,
            recursive=not args.no_recursive,
            progress=on_progress,
            key=key,
            include=args.only,
            exclude=args.exclude,
            max_total_size=int(args.max_size * 1024**3) if args.max_size > 0 else 0,
            group_threshold=args.group_threshold,
        )
    except ContainerError as e:
        print(f"[错误] {e}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
    else:
        print()
        print(f"发现 {rep.archives_found} 个封包，成功解包 {len(rep.results)} 个")
        print(f"共解出 {rep.total_files} 个文件，单条目失败 {rep.total_failed}")
        if rep.count_by_kind():
            print("分类统计:")
            for kind, n in sorted(rep.count_by_kind().items(), key=lambda x: -x[1]):
                print(f"  {kind}: {n}")
        for e in rep.errors:
            print(f"  [提示] {e}", file=sys.stderr)

    return 0 if not rep.errors or all(e.startswith("已从压缩包") for e in rep.errors) else 1


def cmd_unpack(args: argparse.Namespace) -> int:
    registry = default_registry()
    orch = Orchestrator(registry)
    classify = not args.no_classify

    key = None
    if args.key_file:
        try:
            key = prepare_key_file(args.key_file)
        except (OSError, ValueError) as e:
            print(f"[错误] 无法读取密钥块: {e}", file=sys.stderr)
            return 2

    multi = len(args.archive) > 1
    payloads: list[dict] = []
    exit_code = 0

    for archive in args.archive:
        path = Path(archive)
        if not args.json:
            print(f"解包: {path.name}")

        try:
            if multi and args.output:
                out = Path(args.output) / path.stem
            else:
                out = args.output
            result = orch.unpack(
                path,
                out,
                classify=classify,
                key=key,
                report=args.report,
                engine=args.engine,
                include=args.only,
                exclude=args.exclude,
                debug_layers=args.debug_layers,
                debug_boxes=args.debug_boxes,
            )
        except UnpackerError as e:
            if args.json:
                payloads.append({"archive": str(path), "error": str(e)})
            else:
                print(f"  [错误] {e}", file=sys.stderr)
            exit_code = 1
            continue

        for w in result.warnings:
            if not args.json:
                print(f"  [警告] {w}", file=sys.stderr)

        if args.json:
            payloads.append(result.to_dict(include_items=False))
            continue

        print(f"  引擎: {result.engine_name}")
        print(f"  输出: {result.output_dir}")
        print(f"  文件数: {result.total}")
        if result.layers_debug:
            print("  分层明细:")
            print(f"    {'版本':10s} {'序':>2s} {'块名':8s} {'尺寸':>11s} {'位置':>13s} {'层序':>4s} {'透明':>4s}")
            for row in result.layers_debug:
                w, h = row["size"]
                print(
                    f"    {row['set']:10s} {row['draw_order']:>2d} {str(row['chunk']):8s}"
                    f" {f'{w}x{h}':>11s} ({row['left']:>4d},{row['top']:>4d})"
                    f" {row['depth']:>4d} {row['opacity']:>4d}"
                )
        if result.skipped:
            print(f"  已跳过: {result.skipped}（被 --only / --exclude 过滤）")
        if classify and result.total:
            counts = result.count_by_kind()
            for kind, cnt in sorted(counts.items(), key=lambda kv: -kv[1]):
                print(f"    {kind.value}: {cnt}")

    if args.json:
        print(json.dumps(payloads, ensure_ascii=False, indent=2))

    return exit_code


def _fmt_size(n: int) -> str:
    """人类可读的大小，如 ``12.3 MiB``。"""
    value = float(n)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} GiB"


def cmd_list(args: argparse.Namespace) -> int:
    key = None
    if args.key_file:
        try:
            key = prepare_key_file(args.key_file)
        except (OSError, ValueError) as e:
            print(f"[错误] 无法读取密钥块: {e}", file=sys.stderr)
            return 2

    orch = Orchestrator(default_registry())
    try:
        entries = orch.list_entries(
            args.archive,
            engine=args.engine,
            key=key,
            include=args.only,
            exclude=args.exclude,
        )
    except UnpackerError as e:
        print(f"[错误] {e}", file=sys.stderr)
        return 1

    if args.grep:
        needle = args.grep.lower()
        entries = [e for e in entries if needle in e.name.lower()]

    if args.json:
        print(
            json.dumps(
                [
                    {
                        "name": e.name,
                        "size": e.size,
                        "uncompressed_size": e.uncompressed_size,
                        "compressed": e.compressed,
                        "extension": e.extension,
                        "metadata": e.metadata,
                    }
                    for e in entries
                ],
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    shown = entries[: args.limit] if args.limit > 0 else entries
    for e in shown:
        flag = "c" if e.compressed else "-"
        print(f"  [{flag}] {_fmt_size(e.uncompressed_size):>10}  {e.name}")

    if len(shown) < len(entries):
        print(f"  … 还有 {len(entries) - len(shown)} 条未显示（用 --limit 调整）")

    total_u = sum(e.uncompressed_size for e in entries)
    total_c = sum(e.size for e in entries)
    print(
        f"\n共 {len(entries)} 个文件，解压后 {_fmt_size(total_u)}"
        f"（归档内 {_fmt_size(total_c)}）"
    )
    if shown and len(entries) == len(shown):
        # 顶部按一级目录粗分，方便快速看清包结构
        groups: dict[str, int] = {}
        for e in entries:
            top = e.name.split("/", 1)[0] if "/" in e.name else "(根目录)"
            groups[top] = groups.get(top, 0) + 1
        if len(groups) > 1:
            print("按一级目录统计:")
            for top, cnt in sorted(groups.items(), key=lambda kv: -kv[1]):
                print(f"  {top}: {cnt}")
    return 0


def cmd_list_engines(args: argparse.Namespace) -> int:
    registry = default_registry()
    print("已注册的引擎:")
    for adapter in registry.all():
        ext = ", ".join(adapter.extensions) or "-"
        caps = [c.value for c in sorted(adapter.capabilities, key=lambda c: c.value)]
        cap_str = ", ".join(caps) if caps else "无"
        print(f"  - {adapter.display_name} ({adapter.engine_id})")
        print(f"      扩展名: {ext}")
        print(f"      能力  : {cap_str}")
    return 0


def cmd_detect(args: argparse.Namespace) -> int:
    registry = default_registry()

    targets: list[Path] = []
    for raw in args.path:
        p = Path(raw)
        if p.is_dir():
            targets.extend(_walk_files(p, depth=args.depth, limit=args.limit_scan))
        else:
            targets.append(p)

    # 扩展名 -> 适配器，用于指出「后缀像但 magic 不符」的误导性文件
    by_ext: dict = {}
    for adapter in registry.all():
        for ext in adapter.extensions:
            by_ext[ext] = adapter

    rows: list[dict] = []
    for p in targets:
        adapter = registry.detect(p)
        hint = None
        if adapter is None:
            guess = by_ext.get(p.suffix.lower())
            if guess is not None:
                hint = f"后缀像 {guess.display_name}，但文件头不符"
        rows.append(
            {
                "path": str(p),
                "engine": adapter.display_name if adapter else None,
                "engine_id": adapter.engine_id if adapter else None,
                "mismatch_hint": hint,
            }
        )

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    recognized = 0
    for row in rows:
        name = Path(row["path"]).name
        if row["engine"]:
            recognized += 1
            print(f"  [OK] {name}  ->  {row['engine']}")
        elif row["mismatch_hint"]:
            print(f"  [??] {name}  ->  {row['mismatch_hint']}")
        else:
            print(f"  [--] {name}  ->  未识别")

    print(f"\n共 {len(rows)} 个文件，识别 {recognized} 个")
    return 0


def _walk_files(root: Path, *, depth: int, limit: int) -> list[Path]:
    """递归收集目录下的文件，受深度与数量上限约束。

    视觉小说的封包往往放在 ``game/``、``pac/`` 这类子目录里，
    只看第一层会漏掉绝大多数文件。
    """
    out: list[Path] = []
    root = root.resolve()
    for p in root.rglob("*"):
        try:
            rel = p.relative_to(root)
        except ValueError:  # pragma: no cover - 理论上不会发生
            continue
        if len(rel.parts) - 1 > depth:
            continue
        if not p.is_file():
            continue
        out.append(p)
        if len(out) >= limit:
            break
    return sorted(out)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "scan":
        return cmd_scan(args)
    if args.command == "unpack":
        return cmd_unpack(args)
    if args.command == "list":
        return cmd_list(args)
    if args.command == "list-engines":
        return cmd_list_engines(args)
    if args.command == "detect":
        return cmd_detect(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
