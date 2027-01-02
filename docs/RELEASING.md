# 发布操作手册

当前版本 **1.7.1**（2027-01-02）。发布助手：`tools/release.py`。

## 发布流程

token 只从环境变量读取，**不要写进文件或命令行历史**：

```bash
export PYPI_TOKEN=<PyPI API token>
export GH_TOKEN=<fine-grained token, Contents: read and write>

python tools/release.py preflight   # 版本一致性 / 工作区 / 测试 / tag 检查
python tools/release.py build       # 清理 dist + 构建 + twine check
python tools/release.py publish     # 上传 PyPI
python tools/release.py github      # 推送 main + tag + Release + 产物
python tools/release.py verify      # 校验 PyPI / Release / CI 端点
```

也可 `python tools/release.py all` 一次跑完。脚本在网络 502/schannel 时自动重试。

**发布前必须**：在 `CHANGELOG.md` 写好 `## [版本号]` 段落，脚本会从中提取 Release 说明。

## 网络故障处理

`git push` 偶发 `502` / `schannel: server closed abruptly`。脚本会直接失败并提示，**不要
立刻改用 API 继续**——API 推送会重写提交 SHA，导致本地与远程分叉。

正确顺序：
1. 重试 `git push origin main`（通常几次内恢复）
2. 确实只能走 API 时：`python tools/release.py api-fallback`
3. API 推送后本地引用落后，恢复后执行：
   `git fetch origin main && git reset --hard origin/main`

`git push --tags` 只推 tag，**不会**自动创建 Release；Release 必须用脚本或 API 单独建。

## 已发布版本

PyPI：https://pypi.org/project/unigal-unpacker/
GitHub Releases：https://github.com/hl352310-cmyk/UniGal-Unpacker/releases

| 版本 | tag | 说明 |
|---|---|---|
| 1.7.1 | `v1.7.1` → `befb81b` | HXV4 无密钥护栏（skip + 警告）+ filter 仅作用受保护条目 + GUI 密钥 json/警告显示（当前）|
| 1.7.0 | `v1.7.0` → `21bd095` | PSB v1–v4 多版本解析 + 压缩壳（MDF/PSZ）+ 样本入库 + HXV4 生成脚本 + `.omv`/`.dbs` 取证 |
| 1.6.0 | `v1.6.0` → `29eb804` | 13 引擎分类/进度/失败计数语义统一 |
| 1.5.1 | `v1.5.1` → `5770f35` | kirikiri 派生落盘路径清洗 + 迁移前基线快照与护栏 |
| 1.5.0 | 未单独发版 | OutputSink 架构重构 + 去标识化 + ruff/mypy 护栏（并入 1.5.1）|
| 1.3.0 | `v1.3.0` → `0d85ad0` | 输出细化归类 |
| 1.2.0 | `v1.2.0` → `96a260d` | PAC 引擎 + 解压上限设置 + 加速 |
| 1.1.0 | `v1.1.0` → `1697c92` | 整游戏批量解包 + 分类 |
| 1.0.2 | `v1.0.2` → `77bc5b5` | 修 KIF 缓存 bug + GUI 过滤器 |
| 1.0.1 | `v1.0.1` → `0b932b3` | OWP 第 12 引擎，417 测试 |
| 1.0.0 | `v1.0.0` → `db6e2b6` | 稳定版，OVK 第 11 引擎，403 测试 |
| 0.7.1 | `v0.7.1` → `95e81e7` | 修 CI 本机路径依赖 |
| 0.7.0 | `v0.7.0` → `b246cdc` | KIF 第 10 引擎 |
| 0.6.0 | `v0.6.0` → `3b8f60d` | G00 type3 + LAC0 |
| 0.5.1 | `v0.5.1` → `3b824a3` | SenrenCxCrypt 解密链路打通 |
| 0.5.0 | `v0.5.0` → `9c736ce` | API 冻结 |
| 0.4.0 | `v0.4.0` → `f476055` | — |
| 0.3.0 | `v0.3.0` → `8db8c6b` | — |
| 0.2.0 | `v0.2.0` → `c2f8c22` | 补建 Release |
| 0.1.1 | `v0.1.1` → `a064ab3` | 补建 Release |
| 0.1.0 | `v0.1.0` → `c51247e` | 首个版本 |

> 只有最新版一行标「当前」；1.4.x ~ 1.6.x 的逐版细节见 `CHANGELOG.md`。

每个版本均用隔离 venv 从 PyPI 安装验证：版本 / 引擎注册 / 真实解包端到端全通过。
逐版细节见 `CHANGELOG.md`。

## 发布后验证记录

- **1.7.1（2027-01-02）**：preflight **931 passed + 16 skipped**（覆盖率 87%）；
  隔离验证用真实游戏替代（Sanoba Witch `bgimage.xp3`，HXV4）：无密钥 109 条目
  全部 skip、0 文件写出、警告明确；带密钥 109 条目全解、107 张 PNG、adler32
  全部匹配、诱饵条目保留明文。桌面安装包 `UniGal-Unpacker-1.7.1-setup.exe`
  （42,658,927 字节，注意首版误打包 1.7.0 产物已重打——PyInstaller 清理旧
  onedir 被批量删除护栏拦截，重打前必须确认 onedir 时间戳）已随 Release 附上
  （3 资产：setup.exe + whl + tar.gz）。CI 对 `befb81b` success。
  **教训**：PyInstaller `--noconfirm` 的旧目录清理可能被 safe-delete 护栏拦下
  而后续步骤照常"成功"，发布安装包前必须核对产物 mtime/字节数。
- **1.7.0（2027-01-02）**：隔离 venv `pip install unigal-unpacker==1.7.0`（从 PyPI
  拉取而非本地 wheel）→ `__version__ == 1.7.0`；`default_registry()` 注册 13 个引擎；
  CLI `unigal --version` 输出 `unigal 1.7.0`；真实 pimg 样本（`v3_pimg_config_message.pimg`）
  `list_entries` 74 条、`unpack` 产出 74 个有效 PNG（0 失败 / 0 跳过）；
  `psb.parse_document` 对 v3 pimg 与 v4 mdf 壳样本解析正常（74 图层键、v4 根 5 键）。
  CI 对 `21bd095` 与 `8db08cd` 均 success。
- **1.7.0 桌面安装包（2027-01-02，补发）**：`packaging/setup.iss` 版本 1.4.6 → 1.7.0、
  SourceDir 修正为 `dist\desktop2`；PyInstaller onedir（141 MB，冒烟检查 exe 验证
  version=1.7.0 / 13 引擎 / 识别 kirikiri / 真实 pimg 74 条目）→ Inno Setup 7 编译出
  `UniGal-Unpacker-1.7.0-setup.exe`（约 40.7 MB），已作为第三个资产上传到
  v1.7.0 Release（1.5.1 / 1.6.0 未发布桌面版，`setup.iss` 当时停在 1.4.6）。
