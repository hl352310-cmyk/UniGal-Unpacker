# 开工记录（2026-12-02）

## 已完成：1.0.0 稳定版发布 ✅

- 版本 0.7.1 → **1.0.0**，PyPI + GitHub Release 均已发布
- 新增 RealLive OVK 引擎（第 11 引擎，413 归档/42524 条目）
- 11 引擎、403 测试、CI 全绿；API 自 0.5.0 冻结无破坏性变更
- tag v1.0.0 → db6e2b6，Release 含 wheel + sdist
- 隔离 venv 验证：1.0.0 / 11 引擎 / OVK 153 条目 OggS

## 已完成：0.7.1 发布 ✅

- 版本 0.7.0 → **0.7.1**，PyPI + GitHub Release 均已发布
- 收录 CI 测试修复；388 测试通过，CI 6 job 全绿
- tag v0.7.1 → 95e81e7，Release 含 wheel + sdist
- 本次 git push 正常（网络恢复），历史未分叉

## 已完成：0.7.0 发布 ✅

- 版本 0.6.0 → **0.7.0**，PyPI + GitHub Release 均已发布
- 收录 CatSystem2 KIF 引擎（第 10 引擎）
- 388 测试通过，隔离 venv 验证 KIF（ADV.XML 明文）+ type3
- tag v0.7.0 → b246cdc，Release 含 wheel + sdist
- git push 偶发 Empty reply，改用 API 推送版本提交

## 已完成：0.6.0 发布 ✅

- 版本 0.5.1 → **0.6.0**，PyPI + GitHub Release 均已发布
- 收录 G00 type3（388/388）与 LAC\0 音频归档（52378 条目）
- 9 个引擎，380 项测试通过
- 隔离 venv 验证：type3 .jpeg（ffd8/ffd9）、LAC 57 条目 OggS、9 引擎
- tag `v0.6.0` → `3b8f60d`，Release 含 wheel + sdist
- 产物上传继续用 curl（urllib 代理 502）

## 已完成：0.5.1 发布 ✅

- 版本 0.5.0 → **0.5.1**，PyPI + GitHub Release 均已发布
- 修正了 CHANGELOG 历史记录：0.5.0 里的 Senren 描述改回"当时实验性"，
  100% 完成的成果归入 0.5.1 章节
- 367 项测试通过、twine check 双 PASSED
- 隔离 venv 从 PyPI 直链安装验证：8 引擎、1120 条目 0 失败、
  `AppConfig.tjs` 文件名恢复、内容头 `fe fe 01 ff fe` 正确
- tag `v0.5.1` → `3b824a3`，Release 含 wheel + sdist
- 发布文档 `docs/RELEASING.md` 更新为 7 个版本
- 工作区干净，`main` 与 `origin/main` 同步（HEAD `44dc50f`）

> 上传 Release 产物时 `uploads.github.com` 代理 502，改用 curl 成功。

## 当前状态（2026-12-02 11:09 校正）

- 版本：**1.0.1**（已发布），tag `v1.0.1` → `0b932b3`
- 工作区：干净，`main` 与 `origin/main` 同步
- 测试：**417 项通过**；CI 6 job 全绿（覆盖率 75.33%，门槛 73%）
- 引擎：**12 个**（yu-ris / kirikiri / renpy / reallive / pak / buriko /
  g00 / keypak / lac / kif / ovk / owp）
- 公共 API 已冻结（`docs/API-STABILITY.md`），冻结断言不要动

## 接下来做什么

1. **CI 覆盖率门槛继续回升**（当前 CI 75.1%~75.2%，门槛 73%）：
   剩余缺口集中在 kirikiri / psb / pimg 的真实样本路径，
   等基线稳定高于 77% 再把门槛提到 75%
2. **可选新格式**（有样本/需求才做）：`.omv`、`.dbs`、PSB v2
   （`.owp` 已完成：XOR 0x39 的 OGG，68 文件/279MB）

### 已完成（本轮）

- [x] 阶段 A 文档纠偏、阶段 B 质量加固（路径依赖 + 合成测试）
- [x] 阶段 D 1.0.0 发布（含新增 OVK 第 11 引擎）

## 工程化约束

- CI 覆盖率门槛现为 **73%**（2026-12-02 从 70% 提升）：补 BURIKO
  DSC/适配器合成测试后，CI 四平台基线 75.13%~75.22%，本机 79%。
  门槛留 2% 余量；等基线稳定高于 77% 再提到 75%。不要反向操作
- 回归清单只存校验值与构造脚本，不含版权素材
  （Sanoba Witch、千恋万花、Kanon/Harmonia、SPRB、白色相簿2、灰色的果实）

## 未完成项（均已明确边界，不要盲目投入）

| 项 | 状态 | 继续所需输入 |
|---|---|---|
| PSB v2 (`MDF\0`) + 递归值树 | 未实现 | 需要 v2 样本；`psb.py` 当前只支持 v3 容器骨架 |
| HXV4 `drip_program.json` 生成内嵌 | 依赖外部工具链 | 需 .NET 8 x86 + `cxdec-hxv4-static-analysis`；纯 Python 啃不动 |
| Senren 其他游戏 | 已支持 | 该游戏的 `xp3filter.tjs` |

## 已攻克（旧记录曾误判为不可行）

| 项 | 真相 |
|---|---|
| G00 type3 | 固定 256B XOR 混淆 JPEG，388/388 解出，见 `docs/G00_TYPE3.md` |
| LAC0 PAK | 白色相簿2 音频归档，9 个/52378 条目，见 `docs/LAC0.md` |
| GAMi DAT | `:GAMi:` 的 dat 是密钥文件；真归档是 KIF `.int`，见 `docs/KIF.md` |

## 关键经验（避免重复踩坑）

- TJS 的 `tjs_int` 乘法是**精确 32 位整数**，用 BigInt 模拟；
  JS Number 的 double 乘法会丢精度（曾误判为 double 语义）
- Cxdec opcode 易错点：`PUSH` 压 reg2、`SHR/SHL` 掩码 `& 0xF`、
  `XOR_VAL` 需 `& U32`、`SHR` 是逻辑右移
- `tools/tjs_reference.js` 是独立交叉验证工具，后续改 Cxdec 先跑它对比
- 代理偶发 502；GitHub API 推送脚本在前面每轮提交里都有，照抄即可
