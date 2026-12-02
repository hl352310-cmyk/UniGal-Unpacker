"""打包验证用 CLI 入口：列出引擎并探测一个归档，不依赖 GUI。

仅用于验证 PyInstaller bundle 是否完整，不作为产品入口。
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from unigal import __version__, default_registry
from unigal.core.registry import EngineRegistry


def main() -> int:
    reg = default_registry()
    print(f"version={__version__}")
    print(f"engines={len(reg)}")
    print("ids=" + ",".join(sorted(a.engine_id for a in reg.all())))
    if len(sys.argv) > 1:
        p = Path(sys.argv[1])
        adapter = reg.detect(p)
        print(f"detect={adapter.engine_id if adapter else 'none'}")
        if adapter:
            print(f"entries={len(adapter.list_entries(p))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
