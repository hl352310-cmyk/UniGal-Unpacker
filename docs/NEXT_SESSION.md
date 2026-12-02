# 开工记录

## 当前状态（2026-12-02 14:24）

- 版本：**1.3.1**（已发布），tag `v1.3.1` → `57e0e88`；工作区正在做 P1 UI 改造
- 工作区：干净，`main` 与 `origin/main` 同步
- 测试：**436 项通过**；CI 6 job 全绿（覆盖率 77%，门槛 73%）
- 引擎：**13 个**（yu-ris / kirikiri / renpy / reallive / pak / buriko /
  g00 / keypak / lac / kif / ovk / owp / pac_signed）
- 公共 API 已冻结并遵循 SemVer（`docs/API-STABILITY.md`），冻结断言不要动

## 接下来做什么

- [x] 整游戏批量解包（1.1.0）：目录/压缩包扫描 + 按类型分类 + --flat
- [x] 用户反馈四项修复（1.2.0）：PAC 引擎 / 解压上限设置 / 压缩包提示 / 大批量加速

1. **CI 覆盖率门槛继续回升**（当前 CI 75.1%~75.3%，门槛 73%）：
   剩余缺口集中在 kirikiri / psb / pimg 的真实样本路径，
   等基线稳定高于 77% 再把门槛提到 75%
2. **可选新格式**（有样本/需求才做）：`.omv`、`.dbs`、PSB v2
   （`.owp` 已完成：XOR 0x39 的 OGG，68 文件/279MB）

## 工程化约束

- CI 覆盖率门槛现为 **73%**（2026-12-02 从 70% 提升）：补 BURIKO
  DSC/适配器合成测试后，CI 四平台基线 75.13%~75.22%，本机 79%。
  门槛留 2% 余量；等基线稳定高于 77% 再提到 75%。不要反向操作
- 回归清单只存校验值与构造脚本，不含版权素材
  （Sanoba Witch、千恋万花、Kanon/Harmonia、SPRB、白色相簿2、灰色的果实）
- 新增样本清单时同步更新 `tests/data/*.json` 与对应回放测试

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
