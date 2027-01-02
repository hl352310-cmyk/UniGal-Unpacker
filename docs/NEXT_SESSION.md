# 开工记录

## 当前状态（2027-01-02）

- 版本：**1.7.1**（已发布：tag `v1.7.1` → `befb81b`，PyPI 与 GitHub Release 3 资产）
- 测试：**931 passed + 16 skipped**（本机含样本；CI 无样本时相关用例自动 skip）
- 静态检查：`python -m ruff check src tests tools` 0 错，
  `python -m mypy src/unigal` 0 错（CI 新增 `static` job）
- 引擎：**13 个**（yu-ris / kirikiri / renpy / reallive / pak / buriko /
  g00 / keypak / lac / kif / ovk / owp / pac_signed）
- 公共 API 已冻结并遵循 SemVer（`docs/API-STABILITY.md`），冻结断言不要动
- **引擎语义统一契约**：`docs/SINK_CONTRACT.md` + `tests/test_sink_contract.py`
  （1.5.x 历史差异见 `docs/SINK_BASELINE.md`）

### 2027-01-02 HXV4 护栏轮（1.7.1，真实用户反馈驱动）

- **现象**：Sanoba Witch（Yuzusoft 的 Kirikiri 版，HXV4 加密）在 GUI 无密钥
  批量解包产出 48118 个乱码文件、分类全是 other、日志毫无提示
- **根因三连**：① HXV4 无密钥时适配器把未解密内容当普通文件写出；
  ② HXV4 包里的版权警告诱饵条目（info.flags=0）被错误套上 filter；
  ③ GUI 批量汇总丢弃每封包的 `result.warnings`，密钥过滤器不含 `.json`
- **修复**：无密钥遇 HXV4 → 全部 skip + 明确警告（进度契约不变）；
  `Xp3Entry.flags` 保留原始值、filter 仅作用 bit31 条目；GUI 批量日志
  去重显示警告与跳过数；密钥过滤器加 `*.json`
- **验证**：真实 `bgimage.xp3` 带密钥 109 条目全解（107 PNG + adler32 全
  匹配 + 诱饵保留明文），无密钥 109 全 skip 0 文件；新增
  `tests/test_hxv4_unpack_guard.py` 5 项
- **经验**：加密归档「索引可读 ≠ 内容可解」，无密钥时宁可 skip 也不写垃圾；
  批量模式必须聚合并展示每封包的 warnings

### 2027-01-02 PSB 样本补齐 + 多版本解析轮（1.7.0 续）

- **样本入库**：从 CC0 1.0 的 `Dual-Vector-Foil/FreeMote.Samples`
  （commit `5c23b060795a5b5d5fd90d47dc538bd2ecd9bc38`）挑 11 个小样本入
  `tests/data/psb_samples/`（约 573 KB，`MANIFEST.json` + `README.md`），
  覆盖 PSB v1 / v2 / v3 / v4（经 mdf 壳）、加密 mdf 壳、mfl / mxb 壳、
  ArrayRoot 根数组、pimg 资源复用
- **PSB 解析扩展**（`src/unigal/engines/kirikiri/psb.py`）：
  - 头部 v1–v4 全支持（头长 40/40/44/56、flags、v3+ 校验和、v4+ 额外块表），
    `compute_checksum` 按版本重算；未知版本 5+ 明确报错
  - 新增 `parse_document` 完整语义解析：键名表（v1 偏移表 / v2+ trie 逆链）、
    字符串解引用、全部值类型码（含 v1 对象布局、ArrayRoot、v4 额外块）、
    `PsbResource`；`filter_stream` 支持 `FLAG_HEADER_FILTERED`（置位但明文
    的样本自动放行），`FLAG_BODY_FILTERED` 明确报错
  - 测试 `tests/test_psb_multiversion.py` 72 项（合成 + 样本 + 可选外部全量
    ≥30 成功、版本覆盖 1–4、白名单 5 个已知失败项）；`tests/_samples.py`
    新增槽位 `UNIGAL_PSB_SAMPLES`
  - 文档新增 `docs/PSB_FORMATS.md`；实测本机 50 个真实 pimg 全部解析成功
- **已知边界**：MT19937 加密 `.m` 壳、`mfl` / `mxb` 壳、`FLAG_BODY_FILTERED`
  正文过滤、需密钥的过滤头样本（如 `kamijo_ps4.psb`）不支持；外部 5 个
  白名单失败项已记录在 `docs/PSB_FORMATS.md` §8
- 测试：854 → **926 passed + 16 skipped**；ruff / mypy 0 错

### 2027-01-02 未完成项处理轮（1.7.0）

- **PSB 压缩壳**：`psb.unwrap_shell` 支持 `mdf\0` 与 `PSZ\0`（M2 压缩壳），
  各 PSB/pimg 入口自动剥壳；Kirikiri `.pimg` 的 `can_handle` / `list_entries` /
  `unpack` 透明支持壳内 PSB。新增 `tests/test_psb_shell.py` 17 项（含真实 pimg
  剥壳前后逐块 PNG 与值树一致）。**勘误**：`mdf\0` 是压缩壳不是 PSB v2
- **HXV4 一键生成**：新增 `tools/hxv4_program.py`（static recover → x86
  FilterManagerDerive → `DripProgram.load` 校验），17 项单测；对某商业作品
  生成结果与归档程序分别解包同一 xp3，92 个文件 SHA-256 一致
- **`.omv` / `.dbs` 取证**：新增 `docs/SIGLUS_MEDIA.md`——`.omv` 是 SiglusEngine
  视频容器（94/94 结构通过、抽样 2387 个 Ogg 页 CRC 全对、Theora 3.2.1），
  `.dbs` 是游戏数据表，均非归档
- 测试：820 → **854 passed + 16 skipped**；ruff / mypy 0 错；版本一致性通过

### 2027-01-02 发布工具幂等修复

- **`tools/release.py:api()`**：GitHub 对重复创建同名 tag 的 `POST /git/refs`
  实际返回 **422 `Reference already exists`**（不是 409），原逻辑只认 409，
  导致「先手工打 tag 再补 Release」时脚本中止。现把 422 且响应体含
  `already exists` 一并按幂等成功处理；错误信息附带响应体片段便于排查
- 新增 `tests/test_release_tool.py`（6 项）：422/409 幂等、无关 422 仍报错、
  其他 HTTP 错误含响应体、成功解析 JSON、缺 `GH_TOKEN`
- 不影响 wheel/sdist 内容（纯仓库工具链），故未改版本号与 CHANGELOG

### 2027-01-01 1.6.0 引擎语义统一轮

- **classify 统一**：13 引擎默认 `True`、全部透传；keypak / kif / lac 补
  `unigal.core.classify.classify_by_extension`；ovk 默认由 `False` 改为 `True`
- **进度与失败统一**：14 处落盘点统一 `progress_base=1` /
  `progress_on_skip=True` / `progress_on_error=True`；g00 / renpy / kirikiri
  `.pimg` 失败一律走 `sink.fail()` 计入 `failed` 并推进进度；所有适配器设置
  `result.output_dir`
- **护栏**：`tests/test_sink_contract.py` 解析契约表与源码双向比对；
  `tests/test_unified_engine_semantics.py` 5 项内容级回归；历史基线文档与
  测试转为只读快照护栏
- **行为变更**：见 `docs/SINK_CONTRACT.md` 迁移指引；公共 API 签名未变

### 2027-01-01 1.5.1 质量加固轮

- **修复派生落盘路径逃逸隐患**：`kirikiri._write_composites` 此前直接把 PSB
  值树分层组名与 `archive_path.stem` 拼进 `output_dir / name`，未做路径清洗
  （同类问题 `_try_decode_pimg` 早已修过）。现统一 `sanitize_segment` + `unique_path`，
  合法组名输出逐位不变；新增 `tests/test_kirikiri_composites.py` 13 项内容级回归
- **落盘 1.5.0 迁移前基线快照**：`docs/SINK_BASELINE.md` 记录 v1.4.6 的 13 引擎 /
  14 处落盘点参数，`tests/test_sink_baseline.py` 自动解析文档与源码双向比对
- **样本路径入口收拢**：`test_psb.py` / `test_cz4.py` 的散落 `os.environ.get`
  改走 `tests/_samples.py:resolve_env`，新增 `tests/test_samples_helper.py`
  锁定兼容行为；修 Pillow 14 `getdata` 弃用告警
- 1.5.0 的 3 项 P2 遗留已收敛 2 项，第 3 项（派生落盘迁入 `OutputSink`）
  维持刻意不迁入，改以路径清洗 + 内容级回归护栏覆盖

### 2026-12-24 1.5.0 重构轮

- 新增 `unigal.core.sink.OutputSink`，13 个适配器全部迁移（落盘/结果/进度
  语义逐位不变；写盘失败一律上抛，只有显式 `fail()` 才记 failed）
- 真实样本路径环境变量化（`tests/_samples.py` + 清单占位符）
- 接入 ruff/mypy 与 CI `static` job；删除测试里 10 个重复定义的测试类
- 去标识化 + `THIRD-PARTY-NOTICES.md`（GPL 系独立衍生声明与重写计划）
- 已知不一致（各引擎 `classify` 默认值、renpy/g00/pimg 的失败计数差异）
  在 1.5.0 刻意保留未改，已在 **1.6.0 统一**（见 CHANGELOG `## [1.6.0]` 与
  `docs/SINK_CONTRACT.md`）

### 2026-12-03 质量轮（QA 判 NoOne 通过）
- is_g00 高度上限修复（样本 D 的 4 张片尾长图）+ kirikiri 死代码重复清理（-26 行）
- 测试 545 → 740（+195），覆盖率 79% → 85%
- 新增 GUI 端到端冒烟，覆盖用户高频报障的 GUI 链路
- **验证方法可复用**：`is_g00` 改动的安全性用数学论证锁死——
  旧守卫最大通过像素 8192×8192=67.1M < 100M 新上限，
  故旧通过集是新的子集，不可能误杀

### 12-02 一天连发三个版本（1.4.1 → 1.4.2 → 1.4.3）

- **1.4.1**：CZ4 解码 + pimg 残留清理
- **1.4.2**：CZ4 红蓝通道修正 + hover 改进
- **1.4.3**：SenrenCxCrypt 密钥路径修复 + 历史页 + 进度 UX + 批量进度细分

用户两次批评推动质量改进：
1. "bug 太频繁且都是参考库里的" → 发现旧 manifest 测试只校验 hash
   不解码内容，等于无回归保护 → 新增 `test_realgame_regression.py`
2. "该自查修一修" → 修单点之外主动扫全部样本找同类问题

**铁律：修一个 bug = 加一条内容级回归测试 + 主动扫一遍同类。**

## 接下来做什么（2026-12-03 16:59 更新，已完成项归档）

- [x] CI 接入内容级回归：补 `test_progress_granularity_per_entry`
      等合成测试，CI 可跑（3e89c80）
- [x] 全样本扫描覆盖表：9458 包/443322 条目/0 错误，
      见 `docs/SAMPLE_COVERAGE.md`（2131560）
- [x] 梳理 GUI 空壳控件：全页面按钮均有 connect，无遗留（2131560）
- [x] **修 CI 长期红**：`test_cz4` 裸 import PIL 导致五平台全挂，
      已 importorskip + Pillow 入 dev extras（b3488ef）；
      门槛按 CI 实测定为 74%（bd46413），五平台已全绿
- [x] 补覆盖率：pac 适配器 30%→100%、gui/widgets 56%→100%（6f73450）

### 2026-12-03 性能轮（用户报「某些引擎解包慢」）

**结果：KIF 85.7s → 9.1s（9.4x）**，其余引擎也有 1.5~2.3x 提升。

定位与修复（都是用 `tools/bench_unpack.py` 先量再改）：
1. `decipher_stream` 的字节反转是 Python 逐 8 字节循环，10MB 要 1.2s，
   占总解密耗时 72% → numpy 向量化（快 130x），无 numpy 时回退原实现
2. `parse_kif` 每个条目单独 Blowfish 解密（5700 条约 2s）→ 批量解密
3. `_dec_name` 用 `bytes.find()` 线性查表（近千万次调用）→ 256 项预索引
   + 增量取模；评分加剪枝（上限 1.0，超不过就跳过）
4. 逐文件 `mkdir(parents=True)` → `PathAllocator.ensure_parent()` 目录缓存，
   推广到 11 个引擎（keypak 2.3x、ovk 1.5x）

**顺带修正**：明文文件名不再被 52-shift 爆破"逆变换"成乱码
（`AMA_ama_001_001.ogg` → `zmx_VIT_001_001.vCB`）。已核对 45 个真实 KIF
包、40480 条加密条目，输出零变化（加密包名字本就混淆）。

**新增工具**：`tools/bench_unpack.py`（各引擎真实封包解包速率基准）。
**新增测试**：`tests/test_kif_perf_guards.py`（23 项等价性护栏）。

**本轮踩的坑**：
- `pytest --basetemp=<固定目录>` 在本机会 ERROR（清空目录失败），
  导致 5 个测试假失败。要看真实结果就用默认临时目录
- `test_gui_smoke` 的 `window` fixture 在 `MainWindow()` **之后**才替换
  QSettings，而 HistoryPage 构造时已读过真实历史 → 开发机上有历史记录时
  「空状态」断言失败。已修复为替换后调 `history_page.refresh()`

### 下一步候选（按价值排序）

- [x] **覆盖率 74% → 85%**：hxv4/hxv4_crypto/pak/keypak 全部到 100%，
      gui/app 51%→81%，core/batch 66%→96%（2026-12-03）
- [x] **GUI 端到端冒烟**：`tests/test_gui_smoke.py` 10 用例，
      真跨线程 `_start_unpack → UnpackWorker → 历史落库`（2026-12-03）
- [x] **样本 D 的 `.g00`**：非未知格式，是 g00 type2 被 `h>8192` 误杀，
      已改为总像素上限，4 张片尾图全部解出（2026-12-03）

1. **同名隐患待查**：`keypak/cz4.py:194` 也有 `height > 8192` 硬上限。
   目前无 CZ4 超长图的证据，不判定为 Bug；若将来 CZ4 出现"打不开"，
   根因大概率同此。改动前必须有样本证明存在合法超长 CZ4。
2. 观察 1.4.x 用户反馈，新 bug 照旧「加内容级回归 + 主动扫同类」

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
  （样本 A/B/C/D/E/F/H/I/J，代号见 `docs/SAMPLE_COVERAGE.md`）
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
| PSB 版本 1–4 | 已解析（1.7.0） | 头部 v1–v4、键名表、全套值类型与压缩壳已实现，样本见 `tests/data/psb_samples/`，细节见 `docs/PSB_FORMATS.md`。剩余边界：MT19937 加密 `.m` 壳、`mfl`/`mxb` 壳、`FLAG_BODY_FILTERED` 正文过滤、需密钥的过滤头（`kamijo_ps4.psb`） |
| HXV4 `drip_program.json` 生成 | 已固化脚本 | `tools/hxv4_program.py` 一键生成（仍需外部 `cxdec-hxv4-static-analysis` + x86 .NET 8；纯 Python 不内嵌生成）。实测与归档程序解包结果逐文件 SHA-256 一致 |
| `.omv` / `.dbs` | 已查明非归档 | 无需继续：`.omv` 是 SiglusEngine 视频容器（内含完整 Ogg Theora 流），`.dbs` 是游戏数据表，证据见 `docs/SIGLUS_MEDIA.md` |

## 已攻克（旧记录曾误判为不可行）

| 项 | 真相 |
|---|---|
| G00 type3 | 固定 256B XOR 混淆 JPEG，388/388 解出，见 `docs/G00_TYPE3.md` |
| LAC0 PAK | 音频归档，9 个/数万条目，见 `docs/LAC0.md` |
| GAMi DAT | `:GAMi:` 的 dat 是密钥文件；真归档是 KIF `.int`，见 `docs/KIF.md` |
| OVK / OWP | RealLive 语音四百余归档/四万余条目；OWP 是 XOR 0x39 的 OGG |
| CZ4 图片 | `CZ4\0` 私有图片，LZSS + delta 滤波 + PNG 编码；RGB 平面**本身就是 RGB**，不要 BGR 交换 |
| SenrenCxCrypt 密钥 | 样本 A 的 `xp3filter.tjs` 传路径即可，CLI/GUI 经 `prepare_key_file`，可解出数千 PNG |

## 发布记录（近期）

- **1.7.1**（2027-01-02）：HXV4 无密钥护栏 + filter 仅作用受保护条目 + GUI 密钥 json/警告显示，931 测试（tag `v1.7.1` → `befb81b`，3 资产含桌面安装包）
- **1.7.0**（2027-01-02）：PSB v1–v4 多版本解析 + 压缩壳（MDF/PSZ）+ PSB 样本入库 + HXV4 生成脚本 + `.omv`/`.dbs` 取证，926 测试（tag `v1.7.0` → `21bd095`）；隔离 venv 从 PyPI 安装验证通过（版本 / 13 引擎 / pimg 74 块端到端 / PSB 样本解析），CI 对 `21bd095` 与 `8db08cd` 均 success；桌面安装包补发（`setup.iss` 1.4.6 → 1.7.0 + SourceDir 修正，PyInstaller onedir 冒烟通过，`UniGal-Unpacker-1.7.0-setup.exe` 约 40.7 MB 已附到 Release）
- **1.6.0**（2027-01-02）：统一 13 引擎语义契约（classify 默认/进度/失败计数/output_dir），820 测试
- **1.5.1**（2027-01-01）：kirikiri 派生落盘路径清洗 + 质量加固，806 测试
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
