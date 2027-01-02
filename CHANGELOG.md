# 更新日志

## [Unreleased]

## [1.7.1] - 2027-01-02

### 修复

- **HXV4 无密钥不再静默写密文垃圾**（真实用户反馈：Sanoba Witch 无密钥批量
  解包产出 48118 个乱码文件且日志毫无提示）：检测到 HXV4 加密但没有
  `drip_program.json` 时，条目一律**跳过**（进度契约不变）并输出明确警告
  （含 GUI「高级选项 → 密钥块」的加载指引）；不再把未解密内容写成文件。
- **HXV4 filter 只作用于受保护条目**：`Xp3Entry` 新增 `flags` 字段（info
  chunk 原始值），filter 仅对 `flags & 0x80000000` 的条目生效。每个 HXV4
  包里的 `flags=0` 条目是版权警告**诱饵**（157 字节明文），此前会被 filter
  搅成乱码；现保持明文。真实 `bgimage.xp3` 验证：108/109 受保护条目解密后
  adler32 全部匹配、107 张 PNG 可直接查看、诱饵保留原文。
- **GUI 批量解包日志丢失警告**：`_on_batch_finished` 此前只显示全局
  `errors`，每封包的 `result.warnings` 全部丢弃——这正是用户在无提示情况
  下拿到 48k 垃圾文件的直接原因。现在汇总去重显示警告（`[警告·N 个封包]`）
  与跳过计数。

### 改进

- **GUI 密钥加载支持 `drip_program.json`**：文件过滤器从 `*.bin *.dat *.tjs`
  扩为 `*.bin *.dat *.tjs *.json`，tooltip 同步更新；HXV4 游戏现在可以在
  GUI 内直接加载密钥（1.7.0 已有 CLI `--key-file` 支持）。

### 文档

- `docs/DESKTOP.md` 不变（密钥说明已通用）；`docs/RELEASING.md` 版本表更新。

### 验证

- 新增 `tests/test_hxv4_unpack_guard.py`（5 项）：flags 解析、无密钥整体
  skip + 进度契约、非 HXV4 不受影响、filter 仅作用受保护条目（诱饵保持明文）。
  全量测试 926 → **931 passed + 16 skipped**；ruff / mypy 0 错。

## [1.7.0] - 2027-01-02

### 新增

- **PSB 多版本语义解析（v1–v4）**：`psb.read_header` 支持版本 1 / 2 / 3 / 4
  的全部头部布局（头长 40 / 40 / 44 / 56，v3+ 校验和，v4+ 额外块表），
  `psb.compute_checksum` 按版本重算 Adler-32；新增 `psb.parse_document` 完整
  语义解析（键名表：v1 偏移表 / v2+ trie 逆链；字符串表解引用；全部值类型
  码含 v1 对象布局、ArrayRoot 根数组、v4 额外块），`psb.filter_stream` 支持
  `FLAG_HEADER_FILTERED` 头部过滤流（XorShift128 变体，置位但明文的样本自动
  放行）；`FLAG_BODY_FILTERED` 明确报错。`PsbHeader` 新增 `flags` 字段，
  新增 `PsbDocument` / `PsbResource`、`read_key_names` / `read_strings`。
  - **PSB 样本入库**：从 CC0 1.0 的 `Dual-Vector-Foil/FreeMote.Samples`
    （commit `5c23b060`）挑选 11 个小样本入库 `tests/data/psb_samples/`
    （约 573 KB，含 `MANIFEST.json` 与 `README.md`），覆盖 v1 / v2 / v3 / v4、
    mdf 明文壳、mdf 加密壳、mfl / mxb 壳、ArrayRoot 根数组、pimg 资源复用。
  - 新增 `tests/test_psb_multiversion.py`（72 项）：合成构造器 + 真实样本 +
    校验和 + 过滤流 + 畸形输入 + 可选外部全量（`UNIGAL_PSB_SAMPLES`，≥30 个
    成功、版本覆盖 1–4、白名单 5 个已知失败项）。`tests/_samples.py` 新增
    槽位 `UNIGAL_PSB_SAMPLES`。
  - 文档新增 `docs/PSB_FORMATS.md`（头部 / 键名表 / 值类型 / 壳 / 过滤流 /
    样本来源与许可 / 已知边界）；勘误：旧笔记「PSB v2 的 magic 是 `MDF\0`」
    仍不成立——`mdf\0` 是压缩壳，真正的 v2 样本本轮已入库实证。
- **PSB 压缩壳（MDF / PSZ）支持**：`psb.unwrap_shell` 剥离 M2 压缩壳——
  `mdf\0`（+ 原始大小 u32 + zlib 流）与 `PSZ\0`（+ 压缩后大小 + 原始大小 + 0 + zlib 流）；
  `psb.read_header/parse_psb/parse_tree/parse_value_at` 与 `pimg` 各入口都自动剥壳；
  Kirikiri 适配器对 `.pimg` 的 `can_handle` / `list_entries` / `unpack` 透明支持
  壳内 PSB。新增 `tests/test_psb_shell.py`（17 项，含真实 pimg 剥壳前后逐块 PNG
  一致、值树一致）。
  - 勘误：旧笔记称「PSB v2 的 magic 是 `MDF\0`」有误——`mdf\0` 是 **M2 DeFlate 压缩壳**
    （FreeMote Shell 文档），壳内仍是 PSB（版本不定）；真正的 PSB v2 样本本轮已
    从 FreeMote.Samples 入库两个（见上条）。
- **HXV4 派生流程一键化**：新增 `tools/hxv4_program.py`，一条命令串起
  `static_xp3_recover.py` → x86 `FilterManagerDerive` → 用 unigal 的
  `DripProgram.load` 校验产物；工具/dotnet 支持参数、环境变量、仓库同级目录、PATH
  逐级探测。新增 `tests/test_hxv4_program.py`（17 项）。
  - 实测：对新样本生成的 `drip_program.json` 与早先归档版本分别解包同一 `.xp3`，
    92 个输出文件 SHA-256 逐一相同（0 失败 0 警告）。

### 文档

- 新增 `docs/PSB_FORMATS.md`：PSB v1–v4 头部字段表、flags/过滤流、校验和、
  键名表（v1 偏移表 / v2+ trie）、值类型码表、MDF/PSZ 壳、样本来源与许可、
  已知边界。
- 新增 `docs/SIGLUS_MEDIA.md`：`.omv`（SiglusEngine 视频容器，内含完整 Ogg Theora
  流；94/94 结构通过、抽样 2387 页 CRC 全对）与 `.dbs`（游戏数据表）经实测
  **不是归档**，不属于解包目标。
- `docs/HXV4.md` 补一键生成用法与实测结果；`docs/SAMPLE_COVERAGE.md` 补三项取证结论；
  `docs/NEXT_SESSION.md` 更新未完成项边界。

### 验证

- 全量测试 820 → **926 passed + 16 skipped**（本机含真实样本）；ruff / mypy 0 错。

## [1.6.0] - 2027-01-01

### 行为变更（引擎语义统一）

13 个引擎适配器的 `classify` 默认值、进度回调与失败计数语义全部统一，
契约见 `docs/SINK_CONTRACT.md`（1.5.x 迁移前基线保留在 `docs/SINK_BASELINE.md`）：

- `unpack(classify=...)` 默认值统一为 `True`（原 keypak / kif / lac / ovk 为
  `False`），且与 `EngineAdapter` 基类签名一致；`OutputSink` 一律透传
  `classify`，不再有硬编码 `False`。为 keypak / kif / lac 新增通用扩展名
  分类器 `unigal.core.classify.classify_by_extension`。
- 进度统一为 `progress(i + 1, total)`（14 处落盘点 `progress_base=1`、
  `progress_on_skip=True`、`progress_on_error=True`）；每个条目无论成功、
  被筛选跳过还是单条目失败都恰好推进一次，终值必达 `total`。
  pac / pak / reallive 由 `enumerate(..., 1)` 改为 `enumerate(...)`。
- 单条目失败一律走 `OutputSink.fail()`（写 `warnings`、`failed += 1`、
  推进进度）：g00 解码失败去掉 `tick=False`；renpy 单条目提取失败与
  kirikiri `.pimg` 块解码失败不再只记 warning 静默跳过。
- 所有适配器统一设置 `result.output_dir`，与 `Orchestrator` 行为一致。

迁移指引：依赖旧引擎差异的调用方显式传 `classify=False`；依赖进度回调次数
或 `failed` 计数的调用方按 `docs/SINK_CONTRACT.md`「行为变更与迁移指引」调整。

### 护栏与文档

- 新增 `tests/test_sink_contract.py`（契约表与源码双向比对 + 进度/失败单测）
  与 `tests/test_unified_engine_semantics.py`（5 项内容级回归，覆盖分类、
  失败计数与跳过/失败进度）；`tests/test_sink_baseline.py` 转为历史快照结构护栏
- 更新 `EngineAdapter.unpack` 与 `OutputSink` docstring、`README`、
  `docs/API-STABILITY.md`、`docs/NEXT_SESSION.md`、`docs/RELEASING.md`
- 公共 API 签名未变；全量测试 806 → 814 passed（16 skipped），ruff / mypy 0 错。

## [1.5.1] - 2027-01-01

### 修复

- **kirikiri 图层合成派生落盘路径清洗**：`_write_composites` 此前直接把 PSB
  值树里的分层组名与 `archive_path.stem` 拼进 `output_dir / name`，组名含
  `/` / `..` 时可能越界写盘或在 Windows 上失败（`_try_decode_pimg` 早已修过
  同类问题）。现与之一致：先替换分隔符再 `sanitize_segment`，并用 `unique_path`
  防止清洗后撞名覆盖；写盘前确保 `output_dir` 存在，`debug_layers` /
  `debug_boxes` 同步受益。合法组名输出逐位不变。
  新增 `tests/test_kirikiri_composites.py`（13 项内容级回归，覆盖 PNG 签名、
  恶意组名、冲突去重、写盘异常上抛）。
- 修复 `tests/test_cz4.py` 的 Pillow 14 `Image.getdata` 弃用告警，
  优先用 `get_flattened_data` 并兼容 Pillow 9~13。

### 工程护栏

- **落盘 1.5.0 迁移前基线快照 `docs/SINK_BASELINE.md`**：记录 `v1.4.6` 的
  13 个引擎 / 14 处落盘点的 `classify` 默认值与 `OutputSink` 进度开关；
  新增 `tests/test_sink_baseline.py` 自动解析文档与源码双向比对，防止后续
  重构无意改变进度或失败语义。
- **样本路径入口收拢**：`test_psb.py` / `test_cz4.py` 中绕过统一入口的散落
  `os.environ.get` 改走 `tests/_samples.py:resolve_env`，新增槽位
  `UNIGAL_SAMPLE_PIMG` / `UNIGAL_SAMPLE_PIMG_LAYERED` / `UNIGAL_SAMPLE_CZ4`；
  新增 `tests/test_samples_helper.py` 锁定环境变量优先、历史回退与
  `resolve_hint` 兼容旧绝对路径的行为。
- 公共 API 未变，版本号对齐 1.5.1（pyproject / `__init__` /
  `docs/API-STABILITY.md` / README）。全量测试 781 → 806 passed
  （16 skipped 不变），ruff / mypy 0 错。

### 1.5.0 P2 遗留收敛

- [x] 未落盘「迁移前基线快照」 → `docs/SINK_BASELINE.md` + 自动护栏测试
- [x] `resolve_hint` 旧绝对路径兼容行为缺护栏 → `tests/test_samples_helper.py`
- [~] `_write_composites` / `_try_decode_tlg` / `_try_decode_pimg` 迁入
  `OutputSink`：维持刻意不迁入（派生文件名与删原文件耦合，见 `sink.py`
  docstring），改以路径清洗与 `tests/test_kirikiri_composites.py` 内容级回归覆盖

## [1.5.0] - 2026-12-24

### 架构

- **新增 `unigal.core.sink.OutputSink`**：把「路径分配 + 写盘 + 构造
  `ResourceItem` + 推进进度」收敛成一份语义固定的实现，13 个引擎适配器全部
  迁移（`unigal.core` 可导入，但不进顶层 `unigal.__all__`，冻结契约不变）。
  - 写盘失败一律向上抛（不再被静默吞掉）；只有适配器显式捕获后调
    `sink.fail()` 才记 `failed`
  - 重名 `(1)` 后缀、`skipped/failed/warnings/items` 语义、进度回调次数与
    顺序与迁移前逐位一致（每个适配器按历史行为配置 `progress_base` /
    `progress_on_skip` / `progress_on_error`）
  - kirikiri 并行写保留：worker 线程只跑 `sink.write_bytes`，
    allocate / make_item / tick / fail 仍在主线程按 entry 顺序执行
  - 例外：`_write_composites` / `_try_decode_tlg` / `_try_decode_pimg`
    仍直接写 `output_dir/<name>`（生成名来自解码结果而非条目名），理由见
    `sink.py` docstring
- 能力与导出：`KirikiriAdapter` 补声明 `Capability.LAYER_COMPOSITING`；
  `unigal.engines.__all__` 补 `PacSignedAdapter`（此前漏列）
- `EngineAdapter.iter_classifiers` 标记弃用（保留不删）；
  `EngineAdapter.unpack` docstring 注明各适配器 `classify` 默认值不同

### 工程护栏

- pyproject 接入 `[tool.ruff]` / `[tool.mypy]`，dev extras 增 `ruff` / `mypy`；
  CI 新增 `static` job（ubuntu-latest + py3.13，不装 gui）
- 全仓清零 ruff 告警，mypy 0 错；删除测试文件中 10 个完全重复定义的测试类
  （后一份覆盖前一份，名义存在实际未被收集）
- 真实样本路径环境变量化：新增 `tests/_samples.py`
  （`UNIGAL_SAMPLE_ROOT*`，未设时回退历史默认路径，不存在则照旧 skip）；
  `tests/data/*.json` 的 `root_hint` / `source_hint` 改 `$...` 占位符；
  `tools/*` 与 `examples/batch_unpack.py` 同步
- 新增 `tests/test_sink.py`、`tests/test_version_consistency.py`、
  kirikiri 能力声明断言；全量测试 755 → 781 passed（16 skipped 不变）

### 文档与合规

- 新增 `THIRD-PARTY-NOTICES.md`：列明 GPL 系独立衍生文件/文档与重写计划，
  README 许可证节与 `docs/API-STABILITY.md` 链接它
- README / docs / src 去标识化：商业作品名、本机样本路径、样本通过率与
  条目数一律改为中性表述或量级区间；`SenrenCxCrypt` 保留为机制代号并加注
- README：引擎表补 `pac_signed`、新引擎模板改用 `OutputSink`（含
  `filters/debug_layers/debug_boxes` 与 `list_entries`）、架构树补全、
  样本环境变量说明、测试数更新
- 版本号对齐 1.5.0：pyproject / `unigal.__version__` / `docs/API-STABILITY.md`
  （新增版本一致性测试实时校验）

### 已知不一致（刻意保留，未改行为）

- 各适配器 `unpack(classify=...)` 默认值不统一：yuris / buriko / renpy /
  g00 / owp / pac / pak / reallive / kirikiri 默认 `True`；
  keypak / kif / lac / ovk 默认 `False`（且 keypak / kif / lac 即使显式传
  `classify=True` 也不做分类）。为不改变 1.4.x 对外行为，1.5.0 不改默认值。
- renpy 单条目提取失败只写 warning、不计 `failed`、不推进进度；
  g00 解码失败不推进进度；kirikiri `.pimg` 块解码失败只记 warning、不计 `failed`。
- `mypy` 配置保留 `python_version = "3.9"`；mypy ≥ 2.0 会打印一条「3.9 不再
  支持」的提示（退出码仍为 0）。

### P2 遗留

- `_write_composites` / `_try_decode_tlg` / `_try_decode_pimg` 尚未迁入 `OutputSink`
- 未落盘「迁移前基线快照」文件：以既有进度/顺序断言 + `test_sink.py` 单测替代
- `tests/_samples.py:resolve_hint` 仍兼容非占位符的旧绝对路径（方便旧清单）

## [1.4.6] - 2026-12-03

### 性能

- **Kirikiri 加密包解包提速 2.3 倍**（千恋万花 `voice.xp3`，44113 个
  条目 / 1.3GB：109.1s → 47.3s，2.47 → 1.07 ms/文件）。
  瓶颈是 SenrenCxCrypt 每块解密结尾的全局单字节 XOR 用 Python 逐字节
  循环（1.3GB 要 45s，仅 29 MB/s），改用 `bytes.translate` 的 256 项
  映射表在 C 层完成，映射表按 key 缓存。已用全 key × 多种长度验证与
  原实现逐字节一致，解出内容抽查为有效 OGG（OggS 头）。

## [1.4.5] - 2026-12-03

### 性能

- **KIF 引擎解包提速 9.4 倍**（实测 5700 文件 / 387MB：85.7s → 9.1s）。
  瓶颈有三处，全部在"等价改写、结果逐字节不变"的前提下解决：
  1. Blowfish 流解密的字节反转原本是 Python 逐 8 字节循环，10MB 要 1.2s，
     占解密耗时 72%。改用 numpy 向量化（`reshape(-1,4)[:, ::-1]`），
     快约 130 倍；numpy 缺失时保留原循环回退。
  2. 索引解析对每个条目单独调 Blowfish 解密（5700 条约 2s），改为把
     全部 `(offset,size)` 拼成连续缓冲区一次性解密。
  3. 文件名还原的查表用 `bytes.find()` 线性扫描（近千万次调用），改用
     256 项预计算索引表 + 增量取模，并对评分加剪枝。
- **目录创建缓存**：批量解包原本逐文件调 `mkdir(parents=True)`，
  数千个条目时系统调用开销占三成以上。新增
  `PathAllocator.ensure_parent()` 按目录去重，应用于 kif / buriko /
  keypak / kirikiri / lac / ovk / pac / pak / reallive / renpy / yuris。
  实测 keypak 快 2.3 倍、ovk 快 1.5 倍。

### 修复

- **KIF 明文文件名被误变换**：文件名还原原先无条件做 52 次 shift 爆破，
  连本来就可读的名字也会被"逆变换"成乱码（如 `AMA_ama_001_001.ogg`
  → `zmx_VIT_001_001.vCB`）。新增快速路径：明文 + 已知扩展名直接采用。
  已核对 45 个真实 KIF 包、40480 条加密条目，输出零变化（加密包的名字
  本就混淆，不走快速路径），该修正只影响未加密归档的显示。

### 测试基建

- 新增 `tests/test_kif_perf_guards.py`（23 用例）：固化三处提速的等价性
  不变量——numpy 与纯 Python 路径逐字节一致（含 4096 阈值两侧）、
  查表与 `bytes.find` 结果一致、剪枝与完整爆破选出同一名字。

## [1.4.4] - 2026-12-03

### 修复

- **SPRB 片尾长图无法识别**：`is_g00()` 用硬高度上限 `h > 8192` 判断，
  把合法的竖向滚动片尾图（1920×28000 / 18000 / 16000，4 个 g00 type2）
  误判为非 G00。改为总像素上限 `w * h > 100_000_000`，既放行超长图
  又限制画布内存。实测 SPRB/g00 全目录 7897 个 `.g00` 全部通过、0 误伤，
  4 张片尾图均解出有效 PNG。
  安全性可证明：旧上限最大通过 8192×8192=67.1M 像素 < 100M，
  故旧通过集是新通过集的子集，本次改动不会误拒任何原有文件。
- **Kirikiri 适配器死代码重复**：`_IMAGE_SIGS` 与 `sniff_image_ext()`
  在 `kirikiri/__init__.py` 中完整重复定义两次（第二份为死代码），
  删除冗余 26 行。

### 测试基建

- 新增 GUI 端到端冒烟测试 `tests/test_gui_smoke.py`（10 用例）：
  真实跨线程链路 `_start_unpack → UnpackWorker → 历史落库`，
  覆盖历史记录字段、进度回调、按钮状态机、取消流程，
  并含「批量进度卡在 50%」的回归保护。
- 新增 `tests/test_g00_type2.py`（29 用例）、`tests/test_g00_edge.py`（17 用例）。
  其中 `TestPixelCapGuard` 用纯合成头部覆盖像素上限的放行/拒绝/边界，
  并钉死守卫是 `>` 而非 `>=` —— CI 无真实样本时该修复仍有护栏。
- 扩充 hxv4 / hxv4_crypto / pak / keypak / batch / gui 测试共 151 项。
- 覆盖率 **79% → 85%**：hxv4.py 41%→100%、hxv4_crypto.py 54%→100%、
  pak.py 60%→100%、keypak/__init__.py 61%→100%、gui/app.py 51%→81%。
- CI 覆盖率门槛由 74% 提到 80%（按 CI 实测 80.7~80.8% 设定）。
- `pycryptodome` 纳入 dev 依赖，避免 HXV4 加解密链路在 CI 被静默跳过。

## [1.4.3] - 2026-12-02

### 修复（真实游戏样本驱动）

- **千恋万花 SenrenCxCrypt 解不开**：CLI/GUI 把 `xp3filter.tjs` 提前
  提取成 ECB 数组，导致走错解密分支，输出 112 个 hash 名的加密垃圾
  （用户 D:\1）。新增 `prepare_key_file()`，`.tjs` 传路径由适配器按引擎
  选择路径。实测 `evimage1080.xp3` 解出 3451 张 PNG，文件名恢复可读。
  已自查全部用户样本：仅千恋万花使用此加密，修复全覆盖。
- **批量解包进度看似卡死**：进度原来每个封包才更新一次。解 474MB 的
  `fgimage.xp3` 时进度长时间停在 50%。现在细分到条目级，实测回调
  6 次 → 6813 次，最大间隔 1%。
- **"取消"按钮偏移**：解包中按钮文字 `解包中·/··/···` 宽度变化，
  挤动右侧"取消"按钮。固定主按钮宽度后位置恒定。

### 新功能

- **解包历史页**：从空壳变为真实持久化记录（最多 50 条），显示时间、
  来源、引擎、文件数、输出目录，支持"打开目录"和"清空记录"。
- **进度百分比位置设置**：界面新增下拉框，可选"进度条旁"（默认）或
  "不显示"，切换即时生效。

### 测试基建

- 新增 `test_realgame_regression.py`：内容级真实样本回归（CZ4 颜色、
  pimg 清理、批量进度），弥补旧 manifest 测试只校验 hash 不解包的盲区。
- 新增 `test_key_preparation.py`、`test_history.py` 等。累计 493 项测试通过。

## [1.4.2] - 2026-12-02

### 修复与改进

- **CZ4 图片颜色错误**（严重）：1.4.1 的 CZ4 解码把红蓝通道交换了，
  人物肤色、头发整体偏蓝（实测 40 张样本仅 6 张红>蓝）。原因是 CZ4
  的 RGB 平面本身就是 RGB 顺序，不需要 BGR 转换。修正后 34/40 张
  红>蓝，肤色正常。已重新解包验证 99 张全部颜色正确。
- 按钮悬停高亮提高明显度：secondary 12%→22%、ghost 12%→18% 主题色透明填充
- 设置项改为独立块，hover 时整块主题色填充+边框

## [1.4.1] - 2026-12-02

### 修复（真实游戏样本验证）

- **Key PAK 图片无法打开**：Harmonia Full HD Edition 的 `EVENTCG.PAK`
  内条目是 `CZ4\0` 私有压缩图片，此前原样写出成无扩展名文件，看图软件
  打不开。新增 `keypak/cz4.py` 解码器（CZ0-CZ4，LZSS + RGB/alpha delta
  滤波 + 零依赖 PNG 编码），Key PAK 适配器自动解码并补 `.png`。
  参考 GARbro `ImageCZ.cs`（MIT）用 Python 重写。实测 99 张全部解码成功。
- **XP3 内 pimg 残留**：灰色幻影扳机 vol.1 输出里出现 30 个打不开的
  `.pimg`。原因不是没解码——解码早已实现，但成功后没删原始文件。
  现在全块解码成功即删除原 pimg；有块失败则保留并警告，避免丢数据。
  `ResourceItem.path` 改为指向解码后的 PNG。实测 pimg 30 → 0。

测试：482 项通过（新增 13 项 CZ4 / pimg 测试）。

## [1.4.0] - 2026-12-02

### GUI 全面升级（P1 / P2 / 配色体系）

**视觉**
- P1 视觉焕新：9 seed 主题色派生语义色、浅色/深色/OLED 三态；
  统一 960px 内容区；按钮三级层级；引擎页 13 张能力卡片
- 配色体系升级：从单一色相改为 primary / secondary / tertiary
  三通道 + 5 档卡片色，换主题色时整组联动；引擎卡片色块不再固定靛蓝
- 设置页主题色改为 9 个双色圆徽章（Kazumi 风格），不再用下拉框

**交互**
- 拖放区进入高亮、日志分级着色（错误红/警告橙/完成绿）、工具提示
- 页面淡入、高级选项展开、进度条补间、解包中动态点、导航滑动指示条
- 设置页改左右分栏（6 组导航 + 独立内容页），「关于」移到底部胶囊按钮
- 设置导航胶囊选中态滑动动画；全局 hover 改用低透明主题色填充
- 快捷键：Ctrl+O 选文件、Esc 取消、Ctrl+Return 开始解包
- 性能页「重新检测」点击反馈（检测中状态 + 时间戳提示）
- 修复焦点实线框、导航指示条偏移 8px 对齐问题

**设置项**
- 新增 JSON 解包报告、批量递归扫描、校验文件魔数（透传已有 core 能力）
- 新增日志时间戳、日志自动滚动、最近文件 MRU（5 条）
- 单包解包的「按类型分类」现在正确跟随设置（原为硬编码开启）

测试：469 项全绿，GUI 测试未改一行。

### UI 改造 P1（历史记录，未发布）
- P1 改进（依据用户真实截图审查）：
  - 修复中文字体回退失效（QSS 不支持逗号列表 → 单字体 + app.setFont）
  - 修复暗色 seed 派生土黄（固定浅色调 L=0.72/S=0.45，容器 L=0.22/S=0.22）
  - 字重 700/600 → 500；导航加自绘图标 + 3px 选中指示条
  - 按钮层级：开始解包唯一实心，选择按钮描边；高级选项默认折叠
  - 工作台内容区 1000px 居中；拖放区虚线框 + 上传图标；日志限高
  - 引擎页卡片三层层级 + 彩色首字母徽章 + 响应式列数
- P1 审美改进（构图统一）：
  - 新增公共 `ContentArea`：四页统一 960px 居中容器，切换不跳重心
  - 窗口 1200×800；按钮三级（primary 实心自适应 / secondary 描边 / ghost 文字）
  - 文字四级层级 + 页眉分隔线 + 圆形上传图标 + 日志带标题卡片
  - 引擎徽章改靛蓝同色系 5 档；历史页 400×220 空状态；删占位文案
- 设置扩展（用户改进，已同步）：设置页 6 分组 + 8 项真实偏好
  （默认分类/输出后缀/完成提示/启动页/记住窗口/日志行数/
   加速依赖状态/打开上次输出/恢复全部默认）；导航去焦点框；
  Qt 布局三修（tile 返回 QWidget、卡片去 QSS padding、inner 垂直 Expanding）
  - 历史页居中空状态卡片；设置页改 SettingsTile + 中文色名 + 恢复默认
- 新增 `gui/theme.py`：9 seed 色派生语义色、浅色/深色/OLED 三态、
  QSettings 持久化、统一 QPalette 与 QSS（圆角 8/10/12、间距 8/12/16）
- `MainWindow` 改为左侧导航 + `QStackedWidget`：工作台 / 引擎 / 历史 / 设置
- 工作台保留拖放和配置流程；引擎页从注册表动态生成 13 张能力卡片
- 设置页分区展示外观与解包参数（主题模式/主题色/OLED/解压上限/分组阈值）
- 兼容层保留 `btn_unpack`、`cmb_engine`、`edit_output`、`chk_organize`、
  `_set_archive()`、`_archive_filter()` 等全部测试依赖属性
- 469 测试通过（GUI 测试未改一行）

## [1.3.1] - 2026-12-02

### 修复（压缩包处理全链路）
- **RAR 后端误判**：Windows 自带 `tar.exe`（bsdtar）其实能解 RAR，
  但检测要么抛异常、要么优先找到 Git Bash 的 tar.EXE（不认 `D:` 盘符）。
  现在优先用 `C://Windows//System32//tar.exe`，RAR 开箱即用
- **格式按 magic 识别**：此前只看扩展名——真 ZIP 改成 `.bin` 完全不认，
  伪装的 `.zip` 会误报。现在读文件头判定 ZIP/RAR/7z，扩展名仅作兜底
- **损坏压缩包明确报错**：扩展名像压缩包但 magic 不符时，GUI 和 CLI
  都给出明确提示，不再静默当成普通目录扫描
- **7z 不支持算法**（BCJ2 等）：给出换用 7-Zip 转 ZIP 的明确指引
- GUI 提示显示实际识别到的格式（如「RAR 压缩包」），不再笼统说「压缩包」

## [1.3.0] - 2026-12-02

### 新增
- **输出细化归类**：单文件资源（g00/g01/owp）按 `资源类/前缀组/` 两级组织，
  自适应前缀分组（`__sys_bk_bg00` → `event_cg/sys_bk/`），
  超阈值递归细分、防碎片化、序号分桶兜底，无损
- CLI `--group-threshold N`、GUI 设置页「每目录文件上限」，默认 300
- G00 单文件正确归类为 `EVENT_CG`（此前落在 `other`）

### 效果
- SPRB 的 8763 张 g00：平铺万级目录 → 85 个语义组目录，每组 ≤ 300

## [1.2.0] - 2026-12-02

### 新增
- **PAC 引擎**（第 13 引擎）：`PAC ` magic 的 `.pac` 归档，
  次元错位恋人 17 包 / voice.pac 22135 条目验证通过
- 整游戏批量解包中，单文件资源（g00/g01/owp）解到公共目录，
  避免上万张图产生上万个包目录
- 压缩包解压上限可在 GUI「设置」中配置（默认 10GB，0 = 不限）；CLI `--max-size`

### 性能
- G00 type3 XOR 用 numpy 向量化（64 倍），LZSS 用 numba JIT（45 倍），
  均逐字节一致；无依赖时回退纯 Python
- SPRB 全量解包从约 11 分钟降至约 1 分钟

### 修复
- GUI 文件对话框默认即显示 zip/rar/7z，不再需要切换筛选
- RAR 缺 unrar 后端时明确提示并禁用开始按钮，而非静默失败

## [1.1.0] - 2026-12-02

### 新增
- **整游戏批量解包**：`unigal scan <目录|zip|rar|7z>` 自动递归扫描并识别
  其中所有封包，逐个解包；GUI 可直接拖入游戏文件夹或压缩包
- 每包独立输出目录，默认按 9 类资源分目录（event_cg/background/audio/…）；
  CLI `--flat` / GUI 取消勾选则保留包内原始路径结构
- ZIP / 7z 纯 Python 支持；RAR 需系统 unrar 后端（缺失时明确提示）
- 汇总报告 `unigal-scan-report.json`（封包数、文件数、分类统计、错误）
- 路径穿越防护（zip slip）与 10GB 解压上限

## [1.0.2] - 2026-12-02

### 修复
- **KIF 解包内容错误**：Blowfish 实例缓存用 `id(data)` 做键，对象释放后
  id 被复用会命中错误密钥，导致解包内容损坏；改为按归档 seed 缓存。
  该缺陷由新格式回归清单回放发现
- **GUI 文件过滤器**：原只列 `*.ypf *.xp3 *.rpa`，今天新增的 5 个格式
  在 GUI 中选不到；改为从引擎注册表动态生成，覆盖全部 12 引擎扩展名

## [1.0.1] - 2026-12-02

### 新增
- OWP 音频引擎（`owp`，第 12 引擎）：整文件 XOR 0x39 的 OGG，
  68 文件 / 279MB 全部还原，7 项合成测试，详见 `docs/OWP.md`

## [1.0.0] - 2026-12-02

### 新增
- RealLive OVK 语音归档引擎（`ovk`，第 11 引擎）：413 个归档 /
  42524 条目 100% 解析，载荷全部 OggS；7 项合成测试，详见 `docs/OVK.md`

### 稳定性
- 11 个引擎、403 项测试、CI 6 平台/Python 版本全绿
- API 自 0.5.0 冻结至今无破坏性变更，正式宣布稳定

### 修复
- `TestSnapshotCoverage` 不再被本机样本目录缺失连带跳过
- Blowfish 暴露 `encipher_block`（`decipher_block` 的逆），用于构造测试夹具

### 测试
- kif/lac/g00 合成样本测试：三引擎覆盖率 64% → 75%，
  CI 总覆盖率 71.05% → 72.86%

## [0.7.1] - 2026-12-02

### 修复
- `test_kif.py::test_can_handle` 不再依赖本机游戏安装路径，
  改用合成 KIF 归档；CI 四个测试环境从失败恢复全绿

## [0.7.0] - 2026-12-02

### 新增
- CatSystem2 KIF/INT 引擎（`kif`）：灰色的果实加密归档，
  内嵌 Blowfish（小端半字视图）+ 1998 seeding MT19937；
  文件名用 Beaufort shift 暴力破解，**无需游戏 exe/V_CODE2**。
  config/bgm/se/scene/image 实测载荷正确，详见 `docs/KIF.md`
- 8 项 KIF 测试；388 项总测试通过

## [0.6.0] - 2026-12-02

### 新增
- LAC\0 音频归档引擎（`lac`）：白色相簿2 的 BGM/SE/VOICE PAK；
  9 个归档 / 52378 条目实测 100% 解析，载荷为 OggS/WAV。
  文件名 XOR 0xFF 混淆已处理，详见 `docs/LAC0.md`
- G00 type3 解码：Siglus 的 JPEG-xor 变体，内嵌 256 字节 XOR 表，
  无需外部依赖；SPRB 388 个 type3 文件全部解出有效 JPEG。
  type3 输出 `.jpeg`，其余类型仍输出 `.png`
- 7 项 LAC 测试 + 6 项 G00 type3 测试；380 项总测试通过

### 纠错
- 早期将 type3 判为"高熵强加密、不可行"的结论已纠正：
  本质是固定 XOR 表混淆 JPEG（JPEG 本身熵接近 8）

## [0.5.1] - 2026-12-02

### 新增
- **SenrenCxCrypt 完整解密**（千恋万花）：从游戏自带 `xp3filter.tjs`
  读取 scheme，`--key-file xp3filter.tjs` 直接解包；
  全部 16 个包 100% 通过（data.xp3 1119/1119、voice.xp3 44112/44112），
  并自动从 `sen:` 名字表恢复可读文件名
- 修正 xcode VM 最后两处 opcode 语义（`XOR_VAL` 的 u32 掩码、
  `SHR_REG` 逻辑右移），解密成功率从 81% 提升到 100%
- `tools/tjs_reference.js`：Node.js 独立参考实现，用于 Cxdec 变体
  的交叉验证（BigInt 模拟 tjs_int 精确乘法）
- 8 项新测试（`test_cxdec_tjs.py`）

## [0.5.0] - 2026-12-01

### 新增
- Key 社 PAK 引擎（`keypak`）：Kanon / Harmonia Full HD Edition 实测
  52/52 归档解包成功，支持带名字表与数字名两种索引
- `KeyPakAdapter` 顶层导出（向后兼容新增）
- HXV4 解密内嵌：DripValue VM + filter state + Hxv4 表 XChaCha20-Poly1305 解密。
  `--key-file drip_program.json` 可直接解包 HXV4 加密 XP3；
  Sanoba Witch `data.xp3` 4088 条目实测 0 失败，解出有效 TJS2100 脚本
- `load_key_file` 支持 `.json`（HXV4 drip program）路径透传
- SenrenCxCrypt 文件名表恢复（`senren_names`）：千恋万花 data.xp3
  实测恢复 1113 条 hash→文件名映射

### 研究结论
- 千恋万花确认为 SenrenCxCrypt（非 HXV4）；文件名表恢复可用，
  内容解密器当时仍未达可用精度（0.5.1 已完成，见该章节）
- G00 type3 为高熵强加密（7.998 bits/byte），无已知明文/公开实现，
  硬解不可行，见 `docs/G00_TYPE3.md`

## [0.4.0] - 2026-12-01

### 新增
- RealLive G00 位图解码（`g00`）：type 0/1/2 全套 LZSS + PNG 输出，
  SPRB 样本库 8763 个 g00 中 8375 个支持类型抽样 142/142 解码成功
- `G00Adapter` 顶层导出（向后兼容新增）

### 已知限制
- G00 type 3（SPRB 汉化组加密变体，388 文件）暂无公开实现，跳过并提示

### HXV4 静态恢复打通（工具链验证）
- Sanoba Witch `SabbatOfTheWitch.exe` 全链路跑通：PE 资源 → salt → ChaCha8
  解密 STARTUP/BOOTSTRAP → bootstrap.dll → FilterManagerDerive(x86) →
  `drip_program.json`；steam.xp3 3/3、data.xp3 20/20 解密验证通过，
  解出有效 `TJS2100` 脚本。流程见 `docs/HXV4.md`
- KirikiriAdapter 新增 HXV4 检测，给出明确提示（Cxdec 密钥块对 HXV4 无效）

## [0.3.0] - 2026-12-01

### 新增
- BURIKO ARC20 引擎（`buriko`）：索引解析 + DSC FORMAT 1.00 Huffman 解压 +
  BSE 1.0/1.1 外层解密；Amairo Chocolate 20 个 `.arc` 实测
- `BurikoAdapter` 顶层导出（向后兼容新增）

### 修复
- Kirikiri：支持 XP3v2 / KiriKiriZ 的 0x80 兼容包装（真索引在其后 u64）。
  Sanoba Witch / 千恋万花 34 个封包此前被误判为「需密钥」，实际索引是明文 zlib
- KCAP PAK：接受压缩头 `packed_hdr == length` 与 `length - 8` 两种约定，
  修复白色相簿2 中 6/23 个包被跳过的问题

### 验证
- Erewhon YPF：6 个真 YPF 共 4020 文件，0 失败；`ed*.ypf` / `op_chs.ypf`
  实为 MPEG-PS 视频流，正确拒绝
- PAK 专项回归清单（23 包 SHA256 + 索引元数据）+ 回放测试
- GAL_2 样本库 24 个 KRKR XP3 批量解析验证
- 共 331 项测试通过

## [0.2.0] - 2026-12-01

第五个引擎、CI 全面修复。遵循 API 冻结承诺：仅新增导出，无破坏性变更。

### 新增

- KCAP PAK 引擎（白色相簿2）：索引解析 + LZSS 解压（4096 环形 buffer，
  12 位位置 + 4 位长度），numba 加速后 1292 文件解包从 238s 降到 6s
- `PakAdapter` 导出为第五个内置引擎
- `docs/API-STABILITY.md` 承诺的新增导出属于向后兼容扩展

### 修复

- CI：Python 3.9 固定到 `ubuntu-22.04`（ubuntu-latest 26.04 无预编译 3.9）
- CI：Ubuntu job 安装 `libegl1 libgl1`（PySide6 offscreen 必需）；
  GUI 测试在 PySide6 系统库缺失时优雅跳过而非收集失败
- CI：覆盖率门槛按无样本环境设为 75%（本机有样本仍可达 80%+）；
  补 YU-RIS 适配器与 RealLive 分类测试提升无样本基线覆盖率
- CI 全绿：三平台 × 三 Python 版本 6 个 job 全部通过

## [0.1.1] - 2026-12-01

- 对齐发布状态：PyPI 0.1.0 发布后补充的文档提交（发布手册、状态标记等）
  未包含在原 tag 中，0.1.1 使 PyPI 包与 GitHub main/HEAD 完全一致
- 无功能变更；API、引擎、测试均沿用 0.1.0

## [0.1.0] - 2026-12-01

首个发布版本。四引擎、三入口，CLI / GUI / Python 库均可直接使用。

### 引擎与格式

- YU-RIS / Kirikiri / Ren'Py / RealLive 四引擎，CLI + GUI + Python 库三种入口
- XP3 / YPF / RPA / PSB / pimg / TLG0/5/6 / NSA 解析，图层拆分与合成
- 路径安全清洗、JSON 报告、批量解包、内容预览、mmap 流式读取、numba 加速
- 新增 RealLive / NScripter `.nsa` 引擎：clannad `arc*.nsa` 实测 45,506 文件全部解出

### 修复

- TLG6 解码按 arc_unpacker `tlg6_decoder.cc` / FreeMote `TlgImageConverter.cs` 重写：
  Golomb 载荷位移、avg/med 选择位、完整 BGRA 像素读取、B/G/R/A 通道顺序、
  位池尾部 4 字节哨兵、JIT 与纯 Python 路径的字典同步
- `load_key_file` 现在能识别 `.tjs` / `.txt`，直接从 `xp3filter.tjs` 提取 Cxdec 密钥块

### 验收

- TLG6 真实样本验收：重跑 `缘之空/patch.xp3`，101 个此前失败的 TLG6 全部转为 PNG，
  0 警告；101/101 尺寸匹配，抽样肉眼确认图像正常。状态从「待验证」升为「可用」
- RealLive 实战：`arc.nsa` 43,061 + `arc1.nsa` 2,445，共 45,506 文件，0 失败
- 全量实战：`D:\GAL_1` 4 个游戏、23 个封包全部解包成功

### 测试与回归集

- TLG6 端到端回归测试（按参考位流逐位构造，不再是只测常量表）
- CLI / GUI 的 `--key-file` 支持 `xp3filter.tjs`
- CI 覆盖率门槛 80%（实测基线 81%，有/无 numba 两条路径均验证）；
  matrix 增加 macOS，GUI 用例三平台 offscreen 运行
- 真实样本回归集：50 个 pimg 图层几何快照 + 23 个封包的 hash/索引回放，
  **只存校验值不含版权素材**；异常层结构测试确认退回散图而非静默拼错
  （`tools/gen_layer_snapshot.py` / `tools/gen_sample_manifest.py`）
- 共 273 项测试全部通过

### 发布工程

- 冻结公共 API（`docs/API-STABILITY.md`）、两个可运行示例
  （`examples/batch_unpack.py` / `inspect_before_unpack.py`）、API 守门测试
- SPDX license 元数据、完整 Python 版本 classifiers；sdist/wheel 构建验证通过
- **已发布 PyPI**：https://pypi.org/project/unigal-unpacker/0.1.0/ ，
  隔离 venv 安装后 API / CLI / 真实解包端到端验证通过
- **GitHub Release 已创建**，`v0.1.0` tag 与提交已推送
