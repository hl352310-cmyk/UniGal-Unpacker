# HXV4 加密 XP3 静态恢复

## 背景

Kirikiri 的新一代内容保护（HXV4 / DripValue）与经典 Cxdec **完全不同**：

| | Cxdec | HXV4 |
|---|---|---|
| 索引 | 可能加密 | XP3v2 明文 zlib（0x80 包装）|
| 顶层 chunk | 无特殊 | `Hxv4` |
| 文件名 | 明文 | 32 位 hex（hash）|
| 密钥 | `xp3filter.tjs` 的 4096B 密钥块 | 每游戏现场生成的 `drip_program.json` |
| 内容保护 | XOR（key_8/9/10）| DripValue filter state（bulk + boundary XOR）|

**判据**：顶层索引含 `Hxv4` chunk，或条目名形如 32 位 hex。
此时提供 Cxdec 密钥块无效。

## 已验证样本

2026-12-01 在某商业作品上跑通全链路：

- `steam.xp3`：抽查条目全部解密成功，解出 `TJS2100` 脚本
- `data.xp3`：抽查通过

## 依赖

1. Python 3.9+ + `pycryptodome`、`Pillow`
2. **.NET 8 x86 SDK**（因 bootstrap DLL 是 32 位 PE，必须 32 位进程加载）
3. 外部工具链：`hktkqj/cxdec-hxv4-static-analysis`

环境准备（本机实测）：

```bash
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple pycryptodome pillow
git clone https://github.com/hktkqj/cxdec-hxv4-static-analysis.git

# 装 x86 SDK 到项目目录（不污染系统）
powershell -File dotnet-install.ps1 -Channel 8.0 -Architecture x86 \
  -InstallDir D:/GitHub/dotnet-x86 -NoPath
```

## 完整流程

以某商业作品为例（路径用占位符表示）：

### 1. 静态恢复（PE → bres → DLL）

```bash
cd cxdec-hxv4-static-analysis
python src/static_extract/static_xp3_recover.py \
  --exe "<游戏目录>/<游戏>.exe" \
  --work-dir "<工作目录>/sample" --skip-derive --debug
```

输出 `static_recover.summary.json`，含：
- `startup_key` / `bootstrap_key`
- `bootstrap_prefix`
- `archive_unique_key`（来自 DLL 配置表 UNIQUE）
- `final_bootstrap`

产物：`bootstrap.dll`（763KB）。

### 2. 编译并运行 FilterManagerDerive（x86）

```bash
D:/GitHub/dotnet-x86/dotnet.exe build \
  tools/FilterManagerDerive/FilterManagerDerive.csproj -p:PlatformTarget=x86

D:/GitHub/dotnet-x86/dotnet.exe \
  tools/FilterManagerDerive/bin/Debug/net8.0/FilterManagerDerive.dll \
  --dll "<工作目录>/sample/bootstrap.dll" \
  --out "<工作目录>/sample/drip_program.json" \
  --bootstrap-text "<final_bootstrap>" \
  --archive-text "<archive_unique_key>"
```

产出 `drip_program.json`（约 240KB），内含 hxv4_key/nonce、context_u32、
128 条 lane 状态——这是该游戏的"万能钥匙"。

### 3. 验证与提取

```bash
python src/common/xp3_inspect.py verify "path/to/data.xp3" \
  --filter recovered --drip-program "path/to/drip_program.json" --max-entries 20

python src/common/xp3_inspect.py extract-all "out_dir" "path/to/data.xp3" \
  --filter recovered --drip-program "path/to/drip_program.json"
```

### 4. 后处理

解出的文件扩展名为 `.bin`，需按 magic 重新分类（工具自带 `tools/scan_headers.py`）；
Kirikiri 文本是 scrambled UTF-16LE，用 `tools/descramble_files.py` 解扰；
PSB/PIMG 用 `tools/psb_parser.py` 转 PNG。

## 重要约束

- `drip_program.json` **每个游戏、每个版本都不同**，不能跨游戏复用
- 另一类商业作品的 PE 没有 bres 资源，不属于此家族，其加密机制待另查
- 静态恢复不需要启动游戏、不需要调试器

## unigal 的支持范围

`unigal` 已**内嵌 HXV4 解密**（DripValue VM + filter state + Hxv4 表解密），
可用生成的 `drip_program.json` 直接解包：

```bash
# CLI
unigal unpack data.xp3 --key-file drip_program.json -o out_dir

# Python API
from unigal import KirikiriAdapter, default_registry
r = Orchestrator(default_registry()).unpack(
    Path("data.xp3"), Path("out"), key="drip_program.json")
```

不提供 `drip_program.json` 时会给出明确警告（不会误用 Cxdec 密钥块）。
`drip_program.json` 的**生成**仍依赖上述外部工具链 + .NET 8 x86 SDK，
但多步命令已收拢成一条：

```bash
python tools/hxv4_program.py --exe "<游戏目录>/<游戏>.exe" --work-dir work/hxv4
# 产出 work/hxv4/drip_program.json；脚本会自动：
#   1) 调 static_xp3_recover.py（PE -> bres -> bootstrap.dll + summary）
#   2) 用 x86 dotnet 构建并运行 FilterManagerDerive（DLL 已存在则复用，--rebuild 强制重建）
#   3) 用 unigal 自己的 DripProgram.load 校验产物可加载
# 工具探测顺序：--tool-dir / HXV4_TOOL_DIR / 仓库同级 cxdec-hxv4-static-analysis；
#              --dotnet / HXV4_DOTNET / 仓库同级 dotnet-x86/dotnet.exe / PATH
```

实测：对某商业作品生成的新 `drip_program.json` 与早先手工流程归档的版本
分别解包同一 `.xp3`，92 个输出文件 SHA-256 逐一相同（0 失败 0 警告）。

实测：样本集内该机制封包的全部条目解包成功，0 失败。
