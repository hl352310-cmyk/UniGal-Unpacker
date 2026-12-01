# 下次开工清单（2026-12-02）

## 当前状态

- 版本：**0.5.0**（已发 PyPI + GitHub Release）
- 工作区：干净，`main` 与 `origin/main` 同步
- 测试：**367 项通过**
- HEAD：`e42395c feat(senren): complete SenrenCxCrypt decryption (100%)`

## 0.5.0 之后未发版的提交（4 个）

| 提交 | 内容 |
|---|---|
| `bf81c10` | Senren xcode 三处 opcode 笔误修复（37%→81%） |
| `f259845` | 排除假设记录 |
| `e42395c` | **SenrenCxCrypt 100% 完成 + 接入 + 文件名恢复**（8 新测试） |

注：`c5dc5b8`（Senren 判别/文件名表）、`ca2639d`（Key PAK）、
`4507a86`（G00 type3 分析）已包含在 0.5.0 中。

## 建议第一件事：发 0.5.1

SenrenCxCrypt 从"判别出机制但解不开"变成"完整可用"，是实质功能增量。

步骤（照 0.5.0 流程）：
1. `pyproject.toml` 和 `src/unigal/__init__.py` 版本 → `0.5.1`
2. `CHANGELOG.md`：把 Unreleased 内容移入 `[0.5.1] - 2026-12-02`，
   标题用"千恋万花 SenrenCxCrypt 完整解密"；保留 0.5.0 里那条
   "SenrenCxCrypt 解密"的旧描述（0.5.0 里它是研究结论，措辞是
   "内容解密器为实验性"那条已被替换，注意不要重复）
3. `python -m pytest -q` → 367 通过
4. `rm -rf dist build && python -m build` → `python -m twine check dist/*`
5. `twine upload dist/*`（凭据见 `docs/RELEASING.md` 的 PyPI token 用法）
6. 隔离 venv 从 PyPI 安装验证：
   - `unigal.__version__ == "0.5.1"`
   - 用 `xp3filter.tjs` 解包千恋万花 `data.xp3`，检查文件名恢复
7. API 推送版本提交（代理偶发 502，重试即可）
8. 创建 tag `v0.5.1` + Release + 上传 wheel/sdist
9. 更新 `docs/RELEASING.md`（加 0.5.1 行）

## 备选：工程化收尾（若不发版）

- 本机回归清单：把验证过的真实样本整理成 manifest
  （Sanoba Witch data.xp3、千恋万花 16 包、Kanon/Harmonia 52 PAK、SPRB g00）
- **不要动** CI 配置 / 覆盖率门槛（75%）/ 公共 API 冻结断言

## 已知未完成项（不要盲目投入）

| 项 | 状态 | 继续所需输入 |
|---|---|---|
| G00 type3 | 硬解不可行 | 已知明文或解密工具（`docs/G00_TYPE3.md`）|
| LAC0 PAK / GAMi DAT | 无样本 | 真实归档文件 |
| Senren 其他游戏 | 已支持 | 该游戏的 `xp3filter.tjs` |

## 关键经验（避免重复踩坑）

- TJS 的 `tjs_int` 乘法是**精确 32 位整数**，用 BigInt 模拟；
  JS Number 的 double 乘法会丢精度（曾误判为 double 语义）
- Cxdec opcode 易错点：`PUSH` 压 reg2、`SHR/SHL` 掩码 `& 0xF`、
  `XOR_VAL` 需 `& U32`、`SHR` 是逻辑右移
- `tools/tjs_reference.js` 是独立交叉验证工具，后续改 Cxdec 先跑它对比
- 代理偶发 502；GitHub API 推送脚本在前面每轮提交里都有，照抄即可
