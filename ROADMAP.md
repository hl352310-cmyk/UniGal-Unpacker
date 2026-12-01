# 路线图

## 0.1.x — 稳定性

- [x] TLG6 用真实游戏样本验收：缘之空 patch.xp3 101/101 转换成功，尺寸与非空检查通过
- [x] 接入 RealLive / NScripter NSA 引擎：clannad arc*.nsa 共 45,506 文件全部解出
- [x] 为 PSB 图层字段推断补回归样本：50 个 pimg 几何快照 + 异常结构退回散图测试
- [x] 建立真实样本回归集：23 个封包 hash + 索引回放，只存校验值不含素材
- [x] CI 覆盖率门槛 80%（基线 81%）+ GUI offscreen 用例三平台（Ubuntu/Windows/macOS）

## 0.2.0 — 加密与新引擎

- [x] 至少再接入一个常见引擎 → RealLive 已完成（见 0.1.x）
- [x] 下一个候选引擎 → KCAP PAK（白色相簿2）：65 个 pak 样本，LZSS 解压 + numba 加速
- [x] 再下一个候选引擎 → BURIKO ARC20（Amairo Chocolate）：索引 + DSC Huffman + BSE 解密

## 0.3.0 — 格式变体与回归

- [x] XP3v2 / KiriKiriZ 兼容包装：34 个封包被误判为加密，实为明文 zlib 索引
- [x] KCAP 压缩头两种约定（`packed_hdr == length` / `length - 8`），修复 6/23 包
- [x] Erewhon YPF 验证：6 个真 YPF 4020 文件 0 失败；伪装 `.ypf` 的 MPEG-PS 正确拒绝
- [x] PAK 专项回归清单（23 包，只存校验值）+ 回放测试
- [x] HXV4 静态恢复链路验证（Sanoba Witch 全链路跑通，`drip_program.json`
      生成 + XP3 解密验证通过；流程见 `docs/HXV4.md`）
- [x] HXV4 检测与明确提示（避免误用 Cxdec 密钥块）
- [x] HXV4 解密能力内嵌到 unigal（DripValue VM + filter state 全实现了；
      drip_program.json 的生成仍依赖外部工具链 + .NET 8 x86，见 docs/HXV4.md）
- [ ] LAC0 PAK：本地无样本，待补
- [ ] GAMi DAT：现有 `.dat` 实为配置/密钥文件，非归档；待确认真正的归档格式
- [x] G00 type 0/1/2 位图解码（SPRB 8375 文件已覆盖）
- [ ] G00 type 3：SPRB 汉化组加密变体（388 文件）。硬解尝试结论：
  数据熵 7.998 bits/byte（强加密，非 LZSS）；头部前 628 字节在同分辨率
  文件间完全相同（疑似固定密钥块）；无已知明文/公开算法，纯逆向不可行。
  详见 docs/G00_TYPE3.md

## 1.0.0 — 发布

- [x] 打 tag、发布 release、上传 PyPI（2026-12-01 完成，端到端验证通过）
- [x] 冻结 API、迁移指南与完整示例：`docs/API-STABILITY.md` + `examples/` + API 守门测试
- [x] 建立真实样本回归集（不含版权素材本身，只保留校验值与构造脚本）→ 已提前到 0.1.x 完成
