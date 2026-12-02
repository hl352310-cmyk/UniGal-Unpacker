# 桌面版（Windows）

给不想装 Python 的用户：双击安装，开始菜单点开即用。

## 下载与安装

1. 从 [GitHub Releases](https://github.com/hl352310-cmyk/UniGal-Unpacker/releases)
   下载 `UniGal-Unpacker-<版本>-setup.exe`（约 31 MB）
2. 双击安装，一路下一步。可选：创建桌面快捷方式
3. 安装完成，从开始菜单或桌面打开 **UniGal-Unpacker**

> Windows 可能提示"未知发布者"——因为安装包没有代码签名证书。
> 点"更多信息" → "仍要运行" 即可。这是正常的安全提示，不是病毒。

## 使用

### 整游戏一键解包（推荐）

1. 把**整个游戏文件夹**或 **zip/rar/7z 压缩包**拖进窗口，
   或点"选择游戏文件夹"
2. 保持"自动按资源类型分类到子目录"勾选（默认）
3. 点"开始解包"——程序自动扫描其中所有封包、逐个解包

输出结构：每个封包一个独立目录，包内按 `audio/`、`background/`、
`script/`、`event_cg/` 等 9 类分好；另附 `unigal-scan-report.json` 汇总报告。

单文件资源（g00/g01 图片）自动按 `资源类/前缀组/` 两级归类，
例如 `__sys_bk_bg00.g00` → `event_cg/sys_bk/`。
每组默认最多 300 个文件，超出自动按文件名前缀细分。
可在「设置 → 每目录文件上限」调整。

> 想保留包内原始目录结构（找特定剧本/加密文件时有用），
> 取消勾选分类即可。

> RAR 压缩包需要系统装有 unrar/unar/bsdtar；ZIP 和 7z 开箱即用。

### 解单个封包

1. 把封包文件**拖进窗口**，或点"选择封包 / 压缩包"
2. 引擎通常自动识别；识别失败时在"引擎"下拉里手动指定
3. 输出目录默认在封包同目录的 `<名称>_unpacked`，可改
4. 点"开始解包"，进度条走完即可；过程中可取消
5. 窗口下方显示分类统计和日志

支持 13 个引擎、全部扩展名：
`.ypf .xp3 .rpa .nsa .pak .arc .g00 .g01 .int .ovk .owp .pac .pimg`

加密的 Kirikiri 归档需要先点"密钥块"加载密钥文件（`.bin/.dat/.tjs`）。

## 卸载

Windows 设置 → 应用 → 安装的应用 → UniGal-Unpacker → 卸载。
或开始菜单里的"卸载 UniGal-Unpacker"。

## 开发者：重新构建

前置：Python 3.9+、PyInstaller 6.22+、Inno Setup 7。

```bash
# 1. 打 onedir 包（约 107MB）
python -m PyInstaller packaging/unigal.spec --noconfirm \
  --distpath dist/desktop2 --workpath build/desktop3

# 2. 编译 Installer（约 31MB）
ISCC.exe packaging/setup.iss
```

产物：`dist/installer/UniGal-Unpacker-<版本>-setup.exe`

修改版本时，同步更新三处：
`pyproject.toml`、`src/unigal/__init__.py`、`packaging/setup.iss` 的 `AppVersion`。
