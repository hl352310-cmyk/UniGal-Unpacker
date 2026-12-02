"""桌面版入口：PyInstaller 打包用的薄封装。

直接调 GUI 的 main()，不引入额外逻辑。放在 packaging/ 下，
打包时把 src 加进 sys.path（由 spec 处理）。
"""

from __future__ import annotations

import sys
from pathlib import Path

# PyInstaller 环境下 src 已打进包；源码运行时需要加路径
_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from unigal.gui.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
