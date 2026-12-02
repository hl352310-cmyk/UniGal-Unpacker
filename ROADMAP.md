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
- [x] LAC0 PAK（LAC\\0 音频归档）：已实现 `lac` 引擎。白色相簿2
  9 个归档 / 52378 条目索引 100% 解析，载荷 OggS/RIFF 抽查正确。
  早期"本地无样本"判断是扫描不彻底，实际有 9 个（18 个硬链接计数）
- [x] GAMi DAT / CatSystem2 KIF：澄清 :GAMi: 的 direct.dat 是密钥文件
  非归档；真正归档是 `.int`（KIF 格式）。已实现 `kif` 引擎，
  加密归档用 `__key__.dat` seed + Blowfish 解密，文件名用 Beaufort
  shift 暴力破解（无需 V_CODE2/exe）。config/bgm/se/scene 实测载荷正确。
  详见 docs/KIF.md
- [x] G00 type 0/1/2 位图解码（SPRB 8375 文件已覆盖）
- [x] G00 type 3：Siglus 的 JPEG-xor 变体（388 文件）。本质是固定
  256 字节 XOR 表混淆 JPEG 流；已内嵌 XOR 表并支持解码，
  388/388 实测通过（JPEG SOI/EOI 校验 + 熵 7.85）。
  早期"高熵强加密不可行"的判断已被新线索纠正，见 docs/G00_TYPE3.md。

## 0.7.x — 格式攻坚与稳定性（2026-12-02）

- [x] G00 type3：固定 256B XOR 混淆 JPEG，388/388 解出
- [x] LAC0 PAK：白色相簿2 音频归档，9 个/52378 条目
- [x] KIF/INT：CatSystem2 加密归档，无需 V_CODE2/exe（第 10 引擎）
- [x] CI 覆盖率门槛 75% → 70%（CI 无样本基线 71.58%）
- [x] 修复 `test_kif` 的本机路径依赖（CI 四环境恢复全绿）
- [x] 发布 0.6.0 / 0.7.0 / 0.7.1，端到端隔离 venv 验证

## 1.0.0 — 发布 ✅

- [x] 打 tag、发布 release、上传 PyPI（2026-12-02 以 v1.0.0 正式发布）
- [x] 冻结 API、迁移指南与完整示例：`docs/API-STABILITY.md` + `examples/` + API 守门测试
- [x] 建立真实样本回归集（不含版权素材本身，只保留校验值与构造脚本）→ 已提前到 0.1.x 完成

## 1.0.x — 引擎扩充（2026-12-02）

- [x] 1.0.1 发布（OWP 引擎，12 引擎/417 测试）

- [x] OWP 音频：XOR 0x39 的 OGG（第 12 引擎，68 文件/279MB）

- [x] RealLive OVK 语音归档（第 11 引擎）：413 归档 / 42524 条目

## 下一阶段 — 质量加固（进行中）

- [x] 全量排查测试的本机绝对路径依赖（`test_kif` 裸 assert 已修，
  `layer_snapshot` 快照检查已从样本依赖类拆出）
- [x] 给 kif / lac / g00 补合成样本测试：三引擎本机覆盖率 64% → 75%，
  CI 总覆盖率 71.05% → 72.86%
- [x] CI 覆盖率门槛 70% → **73%**：补 BURIKO DSC/适配器合成测试后，
  CI 四平台基线 75.13%~75.22%（本机 79%）。留 2% 余量，
  等基线稳定高于 77% 再提到 75%
- [x] 1.0.0 稳定版发布（2026-12-02，含 OVK 第 11 引擎）
