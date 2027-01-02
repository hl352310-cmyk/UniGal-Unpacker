# 落盘与进度统一契约（1.6.0）

1.5.0 将 13 个引擎适配器的落盘逻辑收敛到 `unigal.core.sink.OutputSink`，
但为了逐位兼容 1.4.6，保留了各引擎历史上的 `classify` 默认值、进度开关与
失败计数差异（见 `docs/SINK_BASELINE.md` 历史快照）。

**1.6.0 起这些差异全部消除**，所有引擎遵循同一份可观测契约。
`tests/test_sink_contract.py` 解析下表并与源码双向比对，防止后续改动破坏契约。

## 统一契约

| 维度 | 1.6.0 统一口径 |
| --- | --- |
| `unpack(classify=...)` 默认值 | `True`（13 个引擎一致，与 `EngineAdapter` 基类签名一致） |
| `sink.classify` | 一律透传 `classify`；不再有硬编码 `False` |
| 分类能力 | 每个引擎提供 `classifier` 或随 `classify` 切换的显式 `kind`；`classify=False` 时所有条目为 `ResourceKind.OTHER` |
| `progress_base` | `1`；配合 `enumerate(entries)`（从 0 起），统一回调 `progress(i + 1, total)` |
| `progress_on_skip` | `True`：被筛选跳过的条目也推进进度 |
| `progress_on_error` | `True`：单条目失败也推进进度 |
| 单条目失败 | 一律走 `OutputSink.fail(i, message)`：写 `warnings`、`failed += 1`、推进进度；不再有「只记 warning 不计 failed」的静默失败 |
| `result.output_dir` | 所有适配器统一设置，与 `Orchestrator` 行为一致 |
| 写盘异常 | 仍一律向上抛出，不吞异常；只有适配器显式捕获后调 `sink.fail()` 才记 `failed` |

## 逐落盘点契约表

| 引擎 | 落盘点 | unpack.classify 默认 | sink.classify | progress_base | progress_on_skip | progress_on_error |
| --- | --- | --- | --- | --- | --- | --- |
| buriko | `src/unigal/engines/buriko/__init__.py#1` | True | classify | 1 | True | True |
| g00 | `src/unigal/engines/g00/__init__.py#1` | True | classify | 1 | True | True |
| keypak | `src/unigal/engines/keypak/__init__.py#1` | True | classify | 1 | True | True |
| kif | `src/unigal/engines/kif/__init__.py#1` | True | classify | 1 | True | True |
| kirikiri | `src/unigal/engines/kirikiri/__init__.py#1` | True | classify | 1 | True | True |
| kirikiri | `src/unigal/engines/kirikiri/__init__.py#2` | True | classify | 1 | True | True |
| lac | `src/unigal/engines/lac/__init__.py#1` | True | classify | 1 | True | True |
| ovk | `src/unigal/engines/ovk/__init__.py#1` | True | classify | 1 | True | True |
| owp | `src/unigal/engines/owp/__init__.py#1` | True | classify | 1 | True | True |
| pac | `src/unigal/engines/pac/__init__.py#1` | True | classify | 1 | True | True |
| pak | `src/unigal/engines/pak/__init__.py#1` | True | classify | 1 | True | True |
| reallive | `src/unigal/engines/reallive/__init__.py#1` | True | classify | 1 | True | True |
| renpy | `src/unigal/engines/renpy/__init__.py#1` | True | classify | 1 | True | True |
| yuris | `src/unigal/engines/yuris/__init__.py#1` | True | classify | 1 | True | True |

`kirikiri#1` 为 `.pimg` 块路径，`#2` 为 `.xp3` 主提取路径。

## 分类来源

| 引擎 | 分类实现 |
| --- | --- |
| buriko / kirikiri / pak / reallive / renpy / yuris | 各自 `classify.py` 的 `classify`（目录与扩展名规则） |
| pac | `pac/__init__.py:_classify` |
| keypak / kif / lac | `unigal.core.classify.classify_by_extension`（通用扩展名规则） |
| g00 / ovk / owp | 单类归档，显式 `kind=EVENT_CG / AUDIO if classify else OTHER` |

## 行为变更与迁移指引（1.5.x → 1.6.0）

- 直接调用 `keypak` / `kif` / `lac` / `ovk` 的 `unpack()` 且不传 `classify` 时，
  结果 `ResourceItem.kind` 不再全是 `OTHER`：前三者按扩展名分类，ovk 标记为 `AUDIO`。
  如需旧行为，显式传 `classify=False`。
- `g00` 解码失败、`kirikiri` `.pimg` 块解码失败、`renpy` 单条目提取失败
  现在都会计入 `result.failed`（从 0 变为 1），并触发一次进度回调。
- `pac` / `pak` / `reallive` 的进度回调从 `progress(i, total)`（i 从 1 起、
  跳过条目不回调）改为 `progress(i + 1, total)`（i 从 0 起、每条目必回调一次）。
  进度最终值仍为 `total`，但回调次数与中间值发生变化。
- 所有适配器现在都设置 `result.output_dir`；此前仅 pac / pak / reallive 设置。

## 刻意不迁入 sink 的派生落盘

`_write_composites` / `_try_decode_tlg` / `_try_decode_pimg` 仍留在
`engines/kirikiri/__init__.py`（详见 `src/unigal/core/sink.py` 模块 docstring）。
其路径清洗与去重护栏由 `tests/test_kirikiri_composites.py` 覆盖。
