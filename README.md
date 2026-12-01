# UniGal-Unpacker

**A cross-engine visual novel unpacker orchestrator.**

一个跨引擎的视觉小说（Galgame）解包编排器。目标是为不同游戏引擎（YU-RIS、Kirikiri、Ren'Py 等）提供**统一的解包入口**，屏蔽底层格式差异，支持资源自动分类和批量流水线处理。

> ⚠️ 项目处于早期开发阶段（Alpha）。目前仅内置 YU-RIS 引擎支持。

## 特性

- 🧩 **插件化架构**：每个引擎是一个适配器，实现统一接口即可扩展
- 🔍 **自动引擎识别**：通过文件头 magic 探测，无需手动指定引擎
- 🏷️ **资源自动分类**：事件 CG / 背景 / 立绘 / 系统 UI / 音频 / 剧本
- 🖥️ **双入口**：既可作为 Python 库使用，也提供 CLI（GUI 计划中）
- 📦 **无外部运行时依赖**：核心仅用 Python 标准库
- 🖼️ **TLG 图像解码**：解包 `.tlg` 时自动转为 PNG（TLG5 已逐像素验证，TLG6 已实现）

## 已支持的引擎

| 引擎 | 引擎 ID | 封包格式 | 加密支持 | 状态 |
|------|---------|----------|----------|------|
| YU-RIS | `yu-ris` | `.ypf` | 否 | ✅ 可用 |
| Kirikiri / KrKrZ | `kirikiri` | `.xp3` | Cxdec（需密钥块）| 🚧 未加密可用，Cxdec 框架已就绪 |
| Ren'Py | `renpy` | `.rpa` | - | 📋 规划 |

## 图像格式支持

| 格式 | 说明 | 状态 |
|------|------|------|
| TLG5 | Kirikiri 快速无损压缩 | ✅ 可用（已逐像素验证）|
| TLG6 | Kirikiri 高压缩率 | 🚧 已实现，待真实样本验证 |
| TLG0 | SDS 封装（内含 TLG5/TLG6）| ✅ 可用 |

> TLG 图像在解包时自动转为 PNG（`*.tlg` → `*.png`），无需外部工具。

## 安装

```bash
# 从源码安装（开发模式）
pip install -e .

# 安装 GUI 依赖（可选）
pip install -e ".[gui]"
```

## 快速开始

### 命令行

```bash
# 解包单个文件
unigal unpack game/data.ypf

# 解包到指定目录
unigal unpack game/data.ypf -o ./output

# 批量解包
unigal unpack game/*.ypf

# 不进行资源分类（仅提取原始文件）
unigal unpack game/data.ypf --no-classify

# 列出已注册的引擎
unigal list-engines
```

### 图形界面（GUI）

```bash
# 安装 GUI 依赖后启动
unigal-gui

# 或直接以模块方式运行
python -m unigal.gui.app
```

GUI 支持：拖拽/选择封包文件 → 自动识别引擎 → 一键解包 → 展示分类结果。

### 作为 Python 库

```python
from unigal import default_registry, Orchestrator

orch = Orchestrator(default_registry())
result = orch.unpack("game/data.ypf")

print(result.engine_name)          # "YU-RIS"
print(result.total)                # 解出的文件数
print(result.count_by_kind())      # 各类资源数量
```

## 架构

```
src/unigal/
├── core/
│   ├── engine.py       # 引擎适配器抽象基类
│   ├── registry.py     # 插件注册中心
│   ├── orchestrator.py # 解包编排器
│   └── models.py       # 数据模型
├── engines/
│   └── yuris/          # YU-RIS 引擎适配器
│       ├── ypf.py      #   YPF 格式解析
│       └── classify.py #   资源分类
├── cli/                # 命令行入口
└── gui/                # GUI（计划中）
```

## 如何添加新引擎

1. 实现 `unigal.core.EngineAdapter` 接口
2. 在 `can_handle()` 中做文件头探测
3. 在 `unpack()` 中实现解包逻辑
4. 通过 `registry.register(YourAdapter())` 注册

```python
from unigal.core import EngineAdapter

class MyEngineAdapter(EngineAdapter):
    engine_id = "my-engine"
    display_name = "My Engine"
    extensions = (".foo",)

    def can_handle(self, path):
        return path.read_bytes()[:4] == b"FOO\x00"

    def unpack(self, archive_path, output_dir, *, classify=True, progress=None):
        # 实现解包逻辑
        ...
```

## 许可证

[MIT](LICENSE)

## 免责声明

本项目仅供学习与技术研究使用。解包游戏资源可能侵犯版权，请勿将提取的资源用于商业用途或非法传播。
