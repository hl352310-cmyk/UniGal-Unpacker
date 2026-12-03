# 开工记录

## 当前状态（2026-12-03 12:10）

- 版本：**1.4.3**（已发布），tag `v1.4.3` → `a4dfd2e`；工作区干净，
  `main` 与 `origin/main` 同步
- 测试：**493 项通过 + 2 skip**（本机全样本）；CI 上约 25 个真样本测试 skip
- 引擎：**13 个**（yu-ris / kirikiri / renpy / reallive / pak / buriko /
  g00 / keypak / lac / kif / ovk / owp / pac_signed）
- 公共 API 已冻结并遵循 SemVer（`docs/API-STABILITY.md`），冻结断言不要动

### 12-02 一天连发三个版本（1.4.1 → 1.4.2 → 1.4.3）

- **1.4.1**：CZ4 解码 + pimg 残留清理
- **1.4.2**：CZ4 红蓝通道修正 + hover 改进
- **1.4.3**：SenrenCxCrypt 密钥路径修复 + 历史页 + 进度 UX + 批量进度细分

用户两次批评推动质量改进：
1. "bug 太频繁且都是参考库里的" → 发现旧 manifest 测试只校验 hash
   不解码内容，等于无回归保护 → 新增 `test_realgame_regression.py`
2. "该自查修一修" → 修单点之外主动扫全部样本找同类问题

**铁律：修一个 bug = 加一条内容级回归测试 + 主动扫一遍同类。**

## 接下来做什么（2026-12-03 开工计划）

1. **CI 接入内容级回归**：真样本测试在 CI 全 skip，等于 CI 无保护。
   做轻量合成样本或把关键不变量改成不依赖真实文件
2. **全样本扫描覆盖表**：跑用户给的 18 个游戏所有封包，
   确认 1.4.3 都能正确解包，整理成覆盖表
3. **梳理 GUI 空壳控件**：历史页曾是空壳混进发布，排查其余页面同类问题
4. CI 覆盖率门槛继续回升（当前门槛 73%）：缺口在 kirikiri/psb/pimg
   真实样本路径，基线稳定高于 77% 再提到 75%
5. **可选新格式**（有样本/需求才做）：`.omv`、`.dbs`、PSB v2

## 工程化约束

- CI 覆盖率门槛现为 **74%**（2026-12-03 从 73% 提升）：补齐 pac 适配器
  与 gui/widgets 合成测试后，**CI 五平台实测 74.25%~74.36%**（本机含样本 79%）。
  教训：本地用 `--deselect` 模拟无样本得 77% 偏乐观，实际 CI 更低，
  提门槛必须以 CI 实测为准。下次提到 75% 前先积累两次绿色基线
- **CI 曾从 1.4.0 起连续失败**：`test_cz4` 裸 `from PIL import Image`，
  Pillow 不在依赖里，CI 收集期 ImportError 五平台全挂。已改
  `pytest.importorskip` + 把 Pillow 加进 dev extras。新测试引入第三方
  import 必须先确认它在 pyproject 的 dev 依赖里
- 回归清单只存校验值与构造脚本，不含版权素材
  （Sanoba Witch、千恋万花、Kanon/Harmonia、SPRB、白色相簿2、灰色的果实）
- 新增样本清单时同步更新 `tests/data/*.json` 与对应回放测试
- **内容级回归优先**：manifest 的 hash 校验抓不到解码错误（CZ4 红蓝反、
  pimg 残留都是这么漏的）。新 bug 必须加「解包后检查内容不变量」的测试
- **密钥文件 `.tjs` 必须传路径**给适配器（`prepare_key_file`），
  不能提前 `load_key_file` 提取 ECB——SenrenCxCrypt 需要整份脚本字节码
- 带 alpha 的图片统计颜色时**只算 alpha=255 的像素**，
  透明区 RGB 无意义会淹没真实分布（CZ4 颜色测试踩过）
- 测试解包会写真实 QSettings（UniGal-Unpacker/Desktop），
  用临时 QSettings 或测完清理，别污染用户配置

## 未完成项（均已明确边界，不要盲目投入）

| 项 | 状态 | 继续所需输入 |
|---|---|---|
| PSB v2 (`MDF\0`) + 递归值树 | 未实现 | 需要 v2 样本；100 个 pimg 中 0 个 v2，`psb.py` 只支持 v3 |
| HXV4 `drip_program.json` 生成内嵌 | 依赖外部工具链 | 需 .NET 8 x86 + `cxdec-hxv4-static-analysis`；纯 Python 啃不动 |
| `.omv` / `.dbs` | 未实现 | `.omv` 是 128MB 视频且非简单 XOR；`.dbs` 不是归档 |

## 已攻克（旧记录曾误判为不可行）

| 项 | 真相 |
|---|---|
| G00 type3 | 固定 256B XOR 混淆 JPEG，388/388 解出，见 `docs/G00_TYPE3.md` |
| LAC0 PAK | 白色相簿2 音频归档，9 个/52378 条目，见 `docs/LAC0.md` |
| GAMi DAT | `:GAMi:` 的 dat 是密钥文件；真归档是 KIF `.int`，见 `docs/KIF.md` |
| OVK / OWP | RealLive 语音 413 归档/42524 条目；OWP 是 XOR 0x39 的 OGG |
| Harmonia CZ4 | `CZ4\0` 私有图片，LZSS + delta 滤波 + PNG 编码；RGB 平面**本身就是 RGB**，不要 BGR 交换 |
| SenrenCxCrypt 密钥 | 千恋万花 `xp3filter.tjs` 传路径即可，CLI/GUI 经 `prepare_key_file`；解出 3451 PNG |

## 发布记录（近期）

- **1.4.3**（2026-12-02）：加密密钥修复 + 历史页 + 进度 UX，493 测试
- **1.4.2**（2026-12-02）：CZ4 红蓝通道修正 + hover 改进
- **1.4.1**（2026-12-02）：CZ4 解码 + pimg 残留清理
- **1.4.0**（2026-12-02）：GUI 大改（主题/导航/设置页）

## 关键经验（避免重复踩坑）

- TJS 的 `tjs_int` 乘法是**精确 32 位整数**，用 BigInt 模拟；
  JS Number 的 double 乘法会丢精度（曾误判为 double 语义）
- Cxdec opcode 易错点：`PUSH` 压 reg2、`SHR/SHL` 掩码 `& 0xF`、
  `XOR_VAL` 需 `& U32`、`SHR` 是逻辑右移
- `tools/tjs_reference.js` 是独立交叉验证工具，后续改 Cxdec 先跑它对比
- 发布流程见 `docs/RELEASING.md`，脚本 `tools/release.py`（token 走环境变量）
- 代理偶发 502 / schannel：git push 优先，失败再走 GitHub API；
  API 推送会重写 SHA，之后需 `git fetch && git reset --hard origin/main`

## 历史发布记录（归档）

- **1.0.2**（2026-12-02）：修 KIF 缓存 + GUI 过滤器，420 测试，tag `77bc5b5`
- **1.0.1**（2026-12-02）：OWP 第 12 引擎，417 测试，tag `0b932b3`
- **1.0.0**（2026-12-02）：稳定版，OVK 第 11 引擎，403 测试，tag `db6e2b6`
- **0.7.1**（2026-12-02）：修 CI 本机路径依赖，388 测试，tag `95e81e7`
- **0.7.0**（2026-12-02）：KIF 第 10 引擎，388 测试，tag `b246cdc`
- **0.6.0**（2026-12-02）：G00 type3 + LAC0，9 引擎/380 测试，tag `3b8f60d`
- **0.5.1**（2026-12-02）：Senren 解密 100%，367 测试，tag `3b824a3`

完整逐版细节见 `CHANGELOG.md` 与 `docs/RELEASING.md`。
