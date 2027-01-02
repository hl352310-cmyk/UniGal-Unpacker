# UniGal-Unpacker

**A cross-engine visual novel unpacker orchestrator.**

一个跨引擎的视觉小说（Galgame）解包编排器。目标是为不同游戏引擎（YU-RIS、Kirikiri、Ren'Py 等）提供**统一的解包入口**，屏蔽底层格式差异，支持资源自动分类和批量流水线处理。

> ✅ **稳定版 1.7.1**。公共 API 自 0.5.0 冻结并遵循 SemVer（见 `docs/API-STABILITY.md`）；13 个引擎的分类/进度/失败计数语义已统一（见 `docs/SINK_CONTRACT.md`）；`.pimg` 支持 MDF/PSZ 压缩壳。
> 已内置 YU-RIS、Kirikiri、Ren'Py、RealLive、KCAP PAK、BURIKO ARC20、RealLive G00、
> Key PAK、LAC0 Audio PAK、CatSystem2 KIF、RealLive OVK、OWP 音频、PAC Archive **十三个引擎**。

## 特性

- 🧩 **插件化架构**：每个引擎是一个适配器，实现统一接口即可扩展
- 🔍 **自动引擎识别**：通过文件头 magic 探测，也可 `--engine` 强制指定
- 🏷️ **资源自动分类**：事件 CG / 背景 / 立绘 / 系统 UI / 音频 / 剧本
- 🖥️ **多入口**：Python 库 / CLI / PySide6 图形界面
- 📦 **无外部运行时依赖**：核心仅用 Python 标准库
- 🖼️ **图像解码**：`.tlg`（TLG0/5/6）与 `.pimg`（PSB 容器）解包时自动转 PNG，多层 CG 按层拆分
- 🧩 **图层合成**：读值树拿到坐标/层序/透明度，把散图拼回完整 CG（含多版本分组）
- 🛡️ **路径安全**：归档内的 `..`、绝对路径、非法字符统一清洗，绝不写出输出目录
- 📄 **JSON 报告**：`--report` 一键导出解包结果清单，便于后续流水线处理
- 👀 **不解包预览**：`unigal list` 直接列出包内文件与目录结构
- 🎯 **选择性解包**：`--only` / `--exclude` 只提取需要的资源，几个 G 的封包也不用全解
- 🧠 **大文件友好**：归档用 `mmap` 只读映射，解 GB 级封包时内存只与单个文件同阶（实测 15.6 MiB 归档峰值 0.3 MiB）

## 已支持的引擎

| 引擎 | 引擎 ID | 封包格式 | 加密支持 | 状态 |
|------|---------|----------|----------|------|
| YU-RIS | `yu-ris` | `.ypf` | 否 | ✅ 可用 |
| Kirikiri / KrKrZ | `kirikiri` | `.xp3`、`.pimg` | Cxdec / HXV4 / Senren | ✅ 未加密 + HXV4 + SenrenCxCrypt 可用 |
| Ren'Py | `renpy` | `.rpa` | 无（RPA-2.0/3.0/3.2）| ✅ 可用 |
| RealLive / NScripter | `reallive` | `.nsa` | 无 | ✅ 可用（真实样本实测）|
| KCAP PAK | `pak` | `.pak` | 无（内置 LZSS）| ✅ 可用（样本集二十余包回归通过）|
| LAC0 Audio PAK | `lac` | `.pak` | 无 | ✅ 可用（真实音频包，数万条目，OggS/WAV）|
| CatSystem2 KIF | `kif` | `.int` | 内置 Blowfish | ✅ 可用（真实加密归档，无需 exe）|
| RealLive OVK | `ovk` | `.ovk` | 无 | ✅ 可用（样本集上万个条目，OGG 语音）|
| OWP audio | `owp` | `.owp` | 内置 XOR 0x39 | ✅ 可用（样本集数十文件，还原 OGG）|
| BURIKO ARC20 | `buriko` | `.arc` | BSE 1.0/1.1（静态）| ✅ 可用（真实样本实测）|
| RealLive G00 | `g00` | `.g00`、`.g01` | 无（type 0/1/2/3）| ✅ 可用（样本集数千文件实测，type3 为 JPEG-xor 已支持）|
| Key PAK | `keypak` | `.pak` | 无 | ✅ 可用（样本集归档全部通过）|
| PAC Archive | `pac_signed` | `.pac` | 无 | ✅ 可用 |

> Kirikiri 加密分两类：经典 Cxdec 通过 `xp3filter.tjs` 密钥块解密；
> 新版 HXV4 通过每个游戏现场生成的 `drip_program.json` 解密
> （已内嵌 DripValue VM + filter state，样本集条目全部通过）。
> 生成 `drip_program.json` 的外部工具链见 `docs/HXV4.md`。
> 经典 Cxdec 的 TJS 变体（SenrenCxCrypt —— 名称为社区沿用的机制代号，
> 与具体作品无关）直接用游戏自带的 `xp3filter.tjs` 解密：
> `unigal unpack data.xp3 --key-file xp3filter.tjs -o out_dir`。
> 实测样本集内全部加密包通过，并自动恢复可读文件名。
> 详见 `docs/SENREN_CXCRYPT.md`。

## 图像格式支持

| 格式 | 说明 | 状态 |
|------|------|------|
| TLG5 | Kirikiri 快速无损压缩 | ✅ 可用（已逐像素验证）|
| TLG6 | Kirikiri 高压缩率 | ✅ 可用（真实样本全部验收通过）|
| TLG0 | SDS 封装（内含 TLG5/TLG6）| ✅ 可用 |
| Pimg (PSB v3) | M2 容器，柚子社图片格式 | ✅ 可用（含多层拆分）|

> TLG / Pimg 在解包时自动转为 PNG，无需外部工具。

### Pimg / PSB

`.pimg` 是 PSB（M2 的通用序列化容器）里装图片的约定。解包时：

- 单块容器 → `<名字>.png`
- 多块容器（分层 CG）→ `<名字>_<块名>.png`，如 `ev113_mm_Ac.png` / `ev113_mm_Aa.png`

真实样本（`ev113_mm.pimg`）解出 6 层：`Ac`/`Bc` 是 1920×1080 底图，
`Aa`/`Ba`、`Ab`/`Bb` 是差分层。多层 CG 常见形态是「同一张图的多分辨率版本」
（如 `ev117a.pimg` 的 15 层 = 3 张 1080p + 12 张缩略图尺寸）。

在数十个真实 `.pimg`（上千个资源块）上验证：容器解析全部通过，
块长度之和与数据区逐字节吻合，全部块头部均为 `TLG0.0`。

**解析程度**：容器骨架（头部偏移表、名字/字符串池、块偏移与长度表、块数据）
＋**递归值树**（对象/数组/标量/字面量，数十个真实样本验证解析恰好消费完树区间）。

### 图层合成

值树里记录了每层的位置与层序，解包时除了输出散图，还会自动合成完整图：

```
ev113_mm_Aa.png  Ab.png  Ac.png  Ba.png  Bb.png  Bc.png     ← 6 张散图
ev113_mm_composed_A.png  ev113_mm_composed_B.png            ← 2 张合成图
```

图层字段是按值在对象中的**位置**推断的（PSB 不保存键名，键 ID 由写入顺序动态分配）：

| 位置 | 含义 |
|------|------|
| 0 / 9 | 高 / 宽 |
| 1 | 图像块号（减去一个偏移得到块下标，偏移按尺寸匹配投票得出）|
| 3 / 6 | left / top |
| 4 | 层序（**depth 越大越靠后**，底图 depth 最大）|
| 5 | 透明度 |

**版本切分**依据层序与满画布底图：一个文件里可能有多张 CG 的不同版本，
每张都以一层铺满画布的底图收尾，按层序升序排列，遇到满画布层就结束当前版本。
（早期按块名首字母分组，遇到中文块名如「背」会把底图和差分拆散，已废弃。）

**层与块的对应**是 `块下标 = 块总数 − 1 − 层序号`：块按「版本倒序 + 组内倒序」存放，
层对象按正序排列，两边正好相反。曾试图用层里的「块号」字段换算，但块号会跳号
（`ev112a` 从 75 直接跳到 73），据此定位会把相邻层的图贴错。

### 性能

1080p 图占绝大多数开销。装了 `numba` 后 LZSS 解压走 JIT，整体比纯 Python 快一个数量级：

| 优化 | 做法 | 效果 |
|------|------|------|
| 块内容去重 | 同内容的块只解码一次（`ev112a` 81 块只有 24 个不同，`ev116a` 112 块只有 19 个）| 解码次数降 3–6 倍 |
| 流程合并 | 解包与合成共用一次解码（原先 `decode_pimg` + `decode_layers` 各解一遍）| 解码量减半 |
| **LZSS JIT** | 热循环交给 numba（自带 LLVM，**不需要 C 编译器**）| 单张解码 1.44s → 0.14s |
| numpy 向量化 | 平面合成是二维前缀和、图层混合是 alpha 合成、底图不透明时直接整块拷贝 | 单组合成 0.87s → 0.17s |
| PNG 压缩级别 | zlib 9 → 6 | 0.83s → 0.35s，体积仅 +0.35% |

实测 `ev112a`（81 块 / 9 个版本 / 90 个产物）端到端：

```
纯 Python     102.9s
+ 去重/numpy   21.4s
+ numba JIT     6.0s     ← 17 倍
```

安装加速依赖（可选，不装也能跑，结果逐像素一致）：

```bash
pip install -e ".[fast]"      # numpy + numba
```

> 两条路径（JIT / 纯 Python）都有测试守着逐像素一致。
> 现在的瓶颈是 PNG 编码与文件写入，不再是解码。

### 真实样本回归集

仓库里保存了两份**只含校验值、不含版权素材**的回归清单：

- `tests/data/layer_snapshot.json` — 数十个真实 pimg 的图层几何（坐标/尺寸/层序/透明度）+ SHA256
- `tests/data/sample_manifest.json` — 二十余个真实封包的 SHA256、条目数、前 20 条索引、产物抽样 hash

对应测试 `test_layer_snapshot.py` / `test_sample_manifest.py` 在本机有样本时自动运行，
没有则跳过（CI 不依赖 GB 级的游戏文件）。改了图层推断或索引解析后，
回放会精确报出哪个文件的哪一层/哪一条索引变了。

样本目录不在默认位置时用环境变量指定（未设时回退作者本机默认路径，
目录不存在则相关用例自动 skip）：

| 环境变量 | 用途 | 清单占位符 |
|---|---|---|
| `UNIGAL_SAMPLE_ROOT` | 主样本根（多数引擎、g00、pimg 测试） | `$UNIGAL_SAMPLE_ROOT` |
| `UNIGAL_SAMPLE_ROOT_1` | 大封包清单样本根 | `$UNIGAL_SAMPLE_ROOT_1` |
| `UNIGAL_SAMPLE_ROOT_2` | 第二样本根（部分回归用例） | `$UNIGAL_SAMPLE_ROOT_2` |
| `UNIGAL_SAMPLE_ROOT_PAK` | KCAP PAK 清单样本根 | `$UNIGAL_SAMPLE_ROOT_PAK` |
| `UNIGAL_SAMPLE_ROOT_PIMG` | 分层 pimg 快照样本根 | `$UNIGAL_SAMPLE_ROOT_PIMG` |

清单里的 `root_hint` / `source_hint` 只保存 `$UNIGAL_SAMPLE_ROOT*` 占位符，
由 `tests/_samples.py` 解析，仓库里不出现本机绝对路径。

样本更新后可重新生成：

```bash
python tools/gen_layer_snapshot.py "$UNIGAL_SAMPLE_ROOT_PIMG" tests/data/layer_snapshot.json
python tools/gen_sample_manifest.py "$UNIGAL_SAMPLE_ROOT_1" tests/data/sample_manifest.json
```

> `output_hashes` 记录的是生成清单那一刻磁盘上的产物。改动解码器后应先重新解包，
> 再重生成清单；生成器只写 hash，不复制任何图像/音频内容。

### 调试

```bash
# 打印每层解析到的坐标/尺寸/层序，并写 <名>_layers.json
unigal unpack ev113_mm.pimg -o out --debug-layers

# 额外输出 <名>_debug_<版本>.png，在合成图上给每层画红框
unigal unpack ev113_mm.pimg -o out --debug-layers --debug-boxes
```

> 已知限制：字段位置布局用 `ev113_mm`(6 层)、`ev117a`(15 层)、`ev112a`(81 层)
> 三个样本标定；遇到结构不符的封包会退回「只输出散图」而不是拼错
> （层数少于 2 时也不做合成）。合成是纯 Python 逐像素混合，1920×1080 约 5–8 秒。

## 安装

```bash
# 从 PyPI 安装
pip install unigal-unpacker

# 从源码安装（开发模式）
pip install -e .

# 可选依赖：GUI / 加速（numba，无需 C 编译器）
pip install -e ".[gui,fast]"
```

## 快速开始

### 命令行

```bash
# 解包单个文件
unigal unpack game/data.ypf

# 解包到指定目录
unigal unpack game/data.ypf -o ./output

# 批量解包（每个归档解到 输出目录/<归档名>/）
unigal unpack game/*.ypf -o ./unpacked

# 不进行资源分类（仅提取原始文件）
unigal unpack game/data.ypf --no-classify

# 只解出想要的资源（通配符或子串，不区分大小写，可多次指定）
unigal unpack game/data.xp3 --only "*.tlg" --only "*.png"
unigal unpack game/data.xp3 --exclude voice     # 跳过语音，省几个 G

# 强制指定引擎（自动识别失败时）
unigal unpack weird.xp3 --engine kirikiri

# 带密钥块解包 Cxdec 加密的 XP3（4KB / 1024 个 u32）
unigal unpack data.xp3 --key-file ecb.bin

# 也可以直接喂游戏的 xp3filter.tjs（自动提取 tempBlock 数组）
unigal unpack data.xp3 --key-file xp3filter.tjs

# 写入 JSON 报告到输出目录
unigal unpack data.xp3 --report

# 机器可读输出（便于脚本串联）
unigal unpack data.xp3 --json

# 只识别引擎，不解包（目录会递归，默认深度 2）
unigal detect game/
unigal detect game/ --depth 4              # 封包埋得更深时
unigal detect game/data.ypf --json

# 只列出归档内文件，不解包（先摸清包结构）
unigal list game/data.xp3
unigal list game/data.xp3 --grep tlg      # 只看带 tlg 的条目
unigal list game/data.xp3 --limit 20      # 只看前 20 条
unigal list game/data.xp3 --json          # 机器可读

# 列出已注册的引擎及其能力
unigal list-engines
```

### 图形界面（GUI）

```bash
# 安装 GUI 依赖后启动
unigal-gui

# 或直接以模块方式运行
python -m unigal.gui.app
```

GUI 支持：拖拽/选择封包 → 自动识别引擎（也可手动指定）→ 加载密钥块（可选）
→ 指定输出目录 → 一键解包 / 取消 → 实时进度与分类结果。

### 作为 Python 库

```python
from unigal import default_registry, Orchestrator

orch = Orchestrator(default_registry())
result = orch.unpack("game/data.ypf")

print(result.engine_name)          # "YU-RIS"
print(result.total)                # 解出的文件数
print(result.count_by_kind())      # 各类资源数量
```

需要报告或自定义密钥时：

```python
from unigal import default_registry, Orchestrator
from unigal.core.orchestrator import REPORT_FILENAME

orch = Orchestrator(default_registry())

# 强制引擎 + 密钥块 + 写报告
result = orch.unpack(
    "game/data.xp3",
    "out/",
    engine="kirikiri",
    key=ecb_list,      # 1024 个 u32，或 Cxdec 实例
    report=True,       # 输出 out/unigal-report.json
)

# 批量解包，单个失败不中断整批
results = orch.unpack_many(["a.xp3", "b.xp3"], "out/", report=True)
for r in results:
    print(r.archive_path.name, r.total, r.warnings)

# 结果可直接序列化
import json
print(json.dumps(result.to_dict(include_items=False), ensure_ascii=False, indent=2))
```

## 安全说明

归档里的文件名来自第三方文件，**不可信**。所有落盘路径都会经过
`unigal.core.paths.safe_relative_path()` 清洗：

| 危险输入 | 处理结果 |
|----------|----------|
| `../../etc/passwd` | `etc/passwd`（丢弃 `..` 段） |
| `C:\Windows\x.dll` | `Windows/x.dll`（去盘符） |
| `/abs/x.png` | `abs/x.png`（转相对） |
| `a<b>c?.png` | `a_b_c_.png`（非法字符替换） |
| `CON`、`nul.txt` | `_CON`、`_nul.txt`（Windows 保留名） |
| 超长名字 | 按 UTF-8 字节截断，保留扩展名 |

同一归档内若两个原名清洗后撞成同一路径，第二个自动加 `(1)` 后缀，不会互相覆盖。

还有一处不可信输入：**Ren'Py 的 RPA 索引是 pickle**。pickle 反序列化可以执行任意代码，
所以这里不用 `pickle.loads`，而是走白名单 `Unpickler`——只放行 `list`/`tuple`/`dict`/
`str`/`bytes`/`int` 等纯数据类型，遇到 `os.system` 之类的全局引用直接拒绝。
正常 RPA 索引只用到这些类型，白名单不会误伤（`test_renpy.py::TestPickleSafety` 覆盖）。

## 架构

```
src/unigal/
├── core/
│   ├── engine.py       # 引擎适配器抽象基类（含能力声明）
│   ├── registry.py     # 插件注册中心
│   ├── orchestrator.py # 解包编排器（识别 / 批量 / 报告）
│   ├── sink.py         # OutputSink：落盘 / 结果 / 进度的统一出口
│   ├── paths.py        # 路径安全清洗与输出路径分配（PathAllocator）
│   ├── reader.py       # mmap 只读映射（避免整包读入内存）
│   ├── filters.py      # --only / --exclude 匹配规则
│   ├── keys.py         # 密钥块加载（ECB / xp3filter.tjs / drip_program.json）
│   ├── scanner.py      # 递归扫描封包（magic 校验）
│   ├── batch.py        # 整游戏批量扫描解包（解压/分类/汇总）
│   ├── organize.py     # 资源归类与前缀分组规划
│   ├── container.py    # zip / rar / 7z 容器解压
│   └── models.py       # 数据模型（ResourceKind / Capability / UnpackResult）
├── engines/            # 13 个内置适配器（每个引擎一个子包）
│   ├── yuris/          #   YU-RIS (.ypf)
│   ├── kirikiri/       #   Kirikiri / KrKrZ (.xp3/.pimg)
│   │   ├── xp3.py / cxdec.py / cxdec_tjs.py / hxv4*.py
│   │   ├── pimg.py / psb.py / tlg.py / senren_names.py
│   │   └── classify.py / murmurhash.py
│   ├── renpy/          #   Ren'Py (.rpa)
│   ├── reallive/       #   RealLive / NScripter (.nsa)
│   ├── pak/            #   KCAP PAK (.pak)
│   ├── lac/            #   LAC0 音频 (.pak)
│   ├── buriko/         #   BURIKO ARC20 (.arc)
│   ├── g00/            #   RealLive G00 (.g00/.g01)
│   ├── ovk/            #   RealLive OVK (.ovk)
│   ├── owp/            #   OWP 音频 (.owp)
│   ├── keypak/         #   Key PAK + CZ4 图片 (.pak)
│   ├── kif/            #   CatSystem2 KIF (.int)
│   └── pac/            #   PAC Archive (.pac)
├── cli/                # 命令行入口（unpack / scan / detect / list / list-engines）
└── gui/                # PySide6 图形界面
```

## 如何添加新引擎

1. 实现 `unigal.core.EngineAdapter` 接口（`can_handle` / `list_entries` / `unpack`）
2. 在 `can_handle()` 中做文件头探测
3. 在 `unpack()` 中实现解包逻辑：落盘统一走 `OutputSink`（`sink.write()` 或低层
   `allocate()` / `write_bytes()` / `make_item()` / `tick()` / `fail()`），
   路径清清洗、重名 `(1)` 后缀与父目录 `ensure_parent` 都由它负责
4. 在 `unigal/__init__.py` 的 `default_registry()` 中注册（并补 `__all__`）

```python
from pathlib import Path

from unigal.core import EngineAdapter, OutputSink
from unigal.core.models import ArchiveEntry, UnpackResult
from unigal.core.reader import open_archive


class MyEngineAdapter(EngineAdapter):
    engine_id = "my-engine"
    display_name = "My Engine"
    extensions = (".foo",)

    def can_handle(self, path: Path) -> bool:
        try:
            with open(path, "rb") as f:
                return f.read(4) == b"FOO\x00"
        except OSError:
            return False

    def list_entries(self, archive_path: Path, *, key=None) -> list[ArchiveEntry]:
        """只解析索引，列出条目（供 `unigal list` 预览，不解包）。"""
        with open_archive(archive_path) as data:
            entries = my_parse_index(data)          # [(name, size, content), ...]
        return [
            ArchiveEntry(name=name, size=size, uncompressed_size=size)
            for name, size, _content in entries
        ]

    def unpack(
        self,
        archive_path: Path,
        output_dir: Path,
        *,
        classify: bool = True,
        progress=None,
        key=None,
        filters=None,
        debug_layers: bool = False,
        debug_boxes: bool = False,
    ) -> UnpackResult:
        result = UnpackResult(archive_path=archive_path, engine_name=self.display_name)
        with open_archive(archive_path) as data:
            entries = my_parse_index(data)          # [(name, size, content), ...]
            sink = OutputSink(
                output_dir,
                result,
                classify=classify,
                filters=filters,
                progress=progress,
                total=len(entries),
                classifier=my_classify,             # 路径 -> ResourceKind
            )
            for i, (name, size, content) in enumerate(entries):
                if not sink.keep(name):
                    sink.skip(i)                    # 记 skipped，并按策略推进进度
                    continue
                # 路径清洗 / 重名 (1) 后缀 / 父目录缓存（PathAllocator）都在
                # sink 内部完成；写盘失败会向上抛，不会静默丢条目。
                sink.write(i, name, content, size=size)
        return result
```

> 需要自己控制落盘流程时用低层接口：`out_path = sink.allocate(name)`（内部走
> `PathAllocator.allocate` + `PathAllocator.ensure_parent`，保证不越界且只
> 建一次目录）→ `sink.write_bytes(out_path, content)` →
> `sink.make_item(name, out_path, size=len(content))` → `sink.tick(i)`；
> 单条目失败要记入结果时调 `sink.fail(i, "提取失败 ...")`。
> 各适配器的 `classify` 默认值不同（见 `EngineAdapter.unpack` docstring）。

## 开发

```bash
pip install -e ".[dev]"
python -m pytest -q --cov=unigal --cov-report=term-missing
```

测试覆盖（共 781 项）：

| 文件 | 覆盖内容 |
|------|----------|
| `test_yuris.py` | YPF 索引解析、压缩提取、资源分类 |
| `test_kirikiri.py` | XP3 索引解析、分段提取、资源分类 |
| `test_cxdec.py` | MurmurHash64B、xcode VM 指令语义、密钥块加载 |
| `test_tlg.py` | TLG5/TLG6/TLG0 解码、TLG6 参考位流端到端、LZSS、PNG 编码 |
| `test_paths.py` | 路径穿越防御、非法字符、保留设备名、重名分配 |
| `test_reader.py` | mmap 映射语义、空文件回退、解包峰值内存上限 |
| `test_filters.py` | `--only`/`--exclude` 通配符、子串、优先级 |
| `test_orchestrator.py` | 引擎识别/强制指定、报告、批量容错、内容列举、CLI 端到端 |
| `test_psb.py` | PSB 整数编码、块表、值树、pimg 解码、图层合成、真实样本端到端 |
| `test_renpy.py` | RPA-2.0/3.0/3.2 头部与索引、XOR 还原、pickle 安全、分类 |
| `test_reallive.py` | NSA 头部/记录/相对偏移、适配器提取、list、分类 |
| `test_layer_snapshot.py` | 数十个真实 pimg 图层几何快照回放、异常结构退回散图 |
| `test_sample_manifest.py` | 二十余个真实封包 hash + 索引重解析 + 产物抽样校验 |
| `test_sink.py` | `OutputSink` 的落盘/重名/筛选/分类/进度/失败语义 |
| `test_version_consistency.py` | pyproject / `__version__` / API-STABILITY 版本一致 |
| `test_public_api.py` | 冻结 API 的导出、签名、结果字段守门 |
| `test_pak.py` | KCAP 索引、LZSS 解压（JIT/纯 Python 一致）、适配器、分类 |
| `test_gui.py` | 窗口状态机、后台线程信号、取消（offscreen 无头运行） |

## 整游戏批量解包（1.1.0 新增）

不用逐个找封包——把整个游戏文件夹或压缩包扔进来，自动扫描、识别、解包、分类：

```bash
unigal scan game/ -o ./out
unigal scan game.zip -o ./out --flat   # 保留包内原始结构
```

输出按每个封包独立目录组织，包内默认按资源类型分
（`audio/`、`background/`、`script/` …）。

单文件资源（g00/g01 图片、owp 音频）自动按 `资源类/前缀组/` 两级归类，
例如 `__sys_bk_bg00.g00` → `event_cg/sys_bk/__sys_bk_bg00.png`。
组大小超过阈值（默认 300）时按文件名前缀自动细分，避免上万张图平铺：
`--group-threshold N` 或 GUI「设置 → 每目录文件上限」可调整。

GUI 里直接拖入文件夹或 zip/rar/7z，并可用复选框切换是否分类。

> RAR 解压需要系统有 unrar/unar/bsdtar；ZIP 和 7z 开箱即用。

## 桌面版（无需 Python）

不想装 Python 的用户，直接下载 Windows 安装包，双击安装后从开始菜单打开：
见 [GitHub Releases](https://github.com/hl352310-cmyk/UniGal-Unpacker/releases)
的 `UniGal-Unpacker-<版本>-setup.exe`，使用说明见 `docs/DESKTOP.md`。

## 发布与 API 稳定性

- `docs/API-STABILITY.md` — 冻结的公共 API、SemVer 策略、版本迁移
- `docs/RELEASING.md` / `tools/release.py` — 分阶段发布流程与发布助手
- `docs/PSB_FORMATS.md` — PSB v1–v4 头部 / 键名表 / 值类型 / 压缩壳 / 样本与边界
- `examples/` — 三个可直接运行的脚本：
  - `all_engines.py`：列出 13 个引擎及能力，或探测单个文件
  - `batch_unpack.py`：批量解包 + 分类汇总（扩展名从 registry 自动取）
  - `inspect_before_unpack.py`：先 `list_entries()` 预览，再选择性解包

```bash
python examples/all_engines.py
python examples/all_engines.py game/data.xp3
python examples/batch_unpack.py "$UNIGAL_SAMPLE_ROOT" ./out
python examples/inspect_before_unpack.py game/data.xp3 ./out
```

## 许可证

[MIT](LICENSE)

第三方代码归属与独立衍生声明见 [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md)。

## 免责声明

本项目仅供学习与技术研究使用。解包游戏资源可能侵犯版权，请勿将提取的资源用于商业用途或非法传播。

## 已知限制

### TLG6 解码（已验收）

旧实现在真实样本（某商业作品 `patch.xp3` 的百余个 `.tlg`）上会解同步。
对照 arc_unpacker 的 `src/dec/kirikiri/tlg/tlg6_decoder.cc` 与 FreeMote 的
`TlgImageConverter.cs`，定位并修正了 6 处移植偏差：

1. Golomb 非零值的载荷应取 `(t >> b)`（先按 `bit_pos` 右移，再跳过前导零），旧代码用了 `(t >> 0)`
2. `filter_types[i] & 1` 应选 avg 滤波，旧实现反了
3. 预测器读的是完整 BGRA 像素（4 字节），旧代码只读了 1 个字节
4. Golomb 通道 0..3 对应 B/G/R/A，内部按 BGRA 打包，写出 RGBA 时才交换 R/B
5. 位池尾部缺 4 字节哨兵：参考实现用 u32 读位，越界字节不参与解码，但 Python 切片会读到错误值
6. numba 路径忽略了手工初始化的 filter_types 字典，JIT 与纯 Python 两条路径结果不一致

`tests/test_tlg.py` 有按参考位流逐位推导的端到端回归，JIT 与纯 Python 两条路径都覆盖。
**真实样本验收（2026-12-01）**：用修复后的解码器重跑该样本，
此前失败的 TLG6 全部转成 PNG，0 警告 0 失败；尺寸与 TLG 头一致，
抽样检查非全空，肉眼可见清晰的中文 UI 文字与边框。状态从「待验证」改为「可用」。
