# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 配置：UniGal-Unpacker 桌面版（Windows）。

构建：
    python -m PyInstaller packaging/unigal.spec --noconfirm

输出：dist/UniGal-Unpacker/  （onedir，启动快、便于排查）
"""

import os
from PyInstaller.utils.hooks import collect_submodules

HERE = os.path.dirname(os.path.abspath(SPEC))
SRC = os.path.join(os.path.dirname(HERE), "src")

# 不 collect_all("PySide6")：那会把 208MB 的整套 Qt SDK 全打进来。
# PyInstaller 的 PySide6 hook 会自动收集实际 import 的 Qt 模块
# （QtCore/QtGui/QtWidgets）及依赖 DLL；这里只补 platforms 插件目录，
# 否则启动报 "Could not find Qt platform plugin windows"。
import PySide6
QT_ROOT = os.path.dirname(PySide6.__file__)
pyside_datas = [
    (os.path.join(QT_ROOT, "plugins", "platforms"), os.path.join("PySide6", "plugins", "platforms")),
]

# 引擎模块全部是静态 import，但保留 collect 以防未来改成动态加载
engine_hidden = collect_submodules("unigal.engines")

a = Analysis(
    [os.path.join(HERE, "unigal_desktop.py")],
    pathex=[SRC],
    binaries=[],
    datas=pyside_datas,
    hiddenimports=engine_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # numpy 内置：G00 type3 的 XOR 向量化有 64 倍加速
        "matplotlib", "numba", "IPython", "jupyter",
        "tkinter", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="UniGal-Unpacker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,           # GUI 应用，不弹黑色控制台
    icon=os.path.join(HERE, "app.ico"),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="UniGal-Unpacker",
)
