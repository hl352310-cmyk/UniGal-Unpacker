# 路线图

## 0.1.x — 稳定性

- [x] TLG6 用真实游戏样本验收：缘之空 patch.xp3 101/101 转换成功，尺寸与非空检查通过
- [x] 接入 RealLive / NScripter NSA 引擎：clannad arc*.nsa 共 45,506 文件全部解出
- [x] 为 PSB 图层字段推断补回归样本：50 个 pimg 几何快照 + 异常结构退回散图测试
- [x] 建立真实样本回归集：23 个封包 hash + 索引回放，只存校验值不含素材
- [x] CI 覆盖率门槛 80%（基线 81%）+ GUI offscreen 用例三平台（Ubuntu/Windows/macOS）

## 0.2.0 — 加密与新引擎

- [ ] 运行时 key dump 通道（索引 hash 需从游戏进程获取）
- [ ] 加密 XP3 端到端验证
- [x] 至少再接入一个常见引擎 → RealLive 已完成（见 0.1.x）
- [x] 下一个候选引擎 → KCAP PAK（白色相簿2）：65 个 pak 样本，LZSS 解压 + numba 加速
- [ ] 再下一个候选引擎（需真实样本再决定）

## 1.0.0 — 发布

- [x] 打 tag、发布 release、上传 PyPI（2026-12-01 完成，端到端验证通过）
- [x] 冻结 API、迁移指南与完整示例：`docs/API-STABILITY.md` + `examples/` + API 守门测试
- [x] 建立真实样本回归集（不含版权素材本身，只保留校验值与构造脚本）→ 已提前到 0.1.x 完成
