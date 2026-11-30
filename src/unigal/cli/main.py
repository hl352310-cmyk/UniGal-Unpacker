"""命令行入口。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from unigal import __version__, default_registry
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

    # unpack 子命令
    p_unpack = sub.add_parser("unpack", help="解包归档文件")
    p_unpack.add_argument("archive", nargs="+", help="归档文件路径（一个或多个）")
    p_unpack.add_argument("-o", "--output", help="输出目录")
    p_unpack.add_argument(
        "--no-classify", action="store_true", help="不进行资源分类"
    )

    # list-engines 子命令
    p_list = sub.add_parser("list-engines", help="列出已注册的引擎")

    return parser


def cmd_unpack(args: argparse.Namespace) -> int:
    orch = Orchestrator(default_registry())
    classify = not args.no_classify

    for archive in args.archive:
        path = Path(archive)
        print(f"解包: {path.name}")
        try:
            result = orch.unpack(path, args.output, classify=classify)
            print(f"  引擎: {result.engine_name}")
            print(f"  输出: {result.output_dir}")
            print(f"  文件数: {result.total}")
            if classify:
                counts = result.count_by_kind()
                for kind, cnt in counts.items():
                    print(f"    {kind.value}: {cnt}")
        except UnpackerError as e:
            print(f"  [错误] {e}", file=sys.stderr)
            return 1
    return 0


def cmd_list_engines(args: argparse.Namespace) -> int:
    registry = default_registry()
    print("已注册的引擎:")
    for adapter in registry.all():
        ext = ", ".join(adapter.extensions)
        enc = "支持加密" if adapter.supports_encryption() else "不支持加密"
        print(f"  - {adapter.display_name} ({adapter.engine_id}) [{ext}] {enc}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "unpack":
        return cmd_unpack(args)
    if args.command == "list-engines":
        return cmd_list_engines(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
