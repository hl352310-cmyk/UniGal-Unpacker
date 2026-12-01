"""命令行入口。

子命令
------
``unigal unpack``
    解包一个或多个归档文件。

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
from unigal.core.keys import load_key_file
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
        help="密钥块文件（二进制，Kirikiri Cxdec 需 4096 字节 / 1024 个 u32）",
    )
    p_unpack.add_argument(
        "--report", action="store_true", help="在输出目录写入 JSON 解包报告"
    )
    p_unpack.add_argument(
        "--json", action="store_true", help="以 JSON 输出结果（便于脚本处理）"
    )

    # -- list-engines --------------------------------------------------
    sub.add_parser("list-engines", help="列出已注册的引擎")

    # -- detect --------------------------------------------------------
    p_detect = sub.add_parser("detect", help="只识别归档所属引擎，不解包")
    p_detect.add_argument("path", nargs="+", help="归档文件或目录")
    p_detect.add_argument(
        "--json", action="store_true", help="以 JSON 输出结果"
    )

    return parser


def cmd_unpack(args: argparse.Namespace) -> int:
    registry = default_registry()
    orch = Orchestrator(registry)
    classify = not args.no_classify

    key = None
    if args.key_file:
        try:
            key = load_key_file(args.key_file)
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
        if classify and result.total:
            counts = result.count_by_kind()
            for kind, cnt in sorted(counts.items(), key=lambda kv: -kv[1]):
                print(f"    {kind.value}: {cnt}")

    if args.json:
        print(json.dumps(payloads, ensure_ascii=False, indent=2))

    return exit_code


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
            targets.extend(sorted(f for f in p.iterdir() if f.is_file()))
        else:
            targets.append(p)

    rows = []
    for p in targets:
        adapter = registry.detect(p)
        rows.append(
            {
                "path": str(p),
                "engine": adapter.display_name if adapter else None,
                "engine_id": adapter.engine_id if adapter else None,
            }
        )

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    recognized = 0
    for row in rows:
        if row["engine"]:
            recognized += 1
            print(f"  [OK] {Path(row['path']).name}  ->  {row['engine']}")
        else:
            print(f"  [--] {Path(row['path']).name}  ->  未识别")

    print(f"\n共 {len(rows)} 个文件，识别 {recognized} 个")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "unpack":
        return cmd_unpack(args)
    if args.command == "list-engines":
        return cmd_list_engines(args)
    if args.command == "detect":
        return cmd_detect(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
