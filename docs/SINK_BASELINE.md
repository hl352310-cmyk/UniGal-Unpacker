# OutputSink 迁移前基线快照（v1.4.6，历史档案）

> **1.6.0 起本表仅作历史对照，不再描述当前源码。** 现行统一契约见
> `docs/SINK_CONTRACT.md`，由 `tests/test_sink_contract.py` 护栏；
> 本文件由 `tests/test_sink_baseline.py` 校验历史快照的结构完整性。

1.5.0 把 13 个引擎适配器的「路径分配 + 写盘 + 构造 `ResourceItem` + 累加
`skipped` / `failed` / `warnings` + 回调 `progress`」收敛到
`unigal.core.sink.OutputSink`。本文件记录**迁移前**（`v1.4.6` tag）逐适配器的
可观测语义，作为 1.5.0 迁移的对照基线。

## 语义列说明

- `unpack.classify 默认`：适配器 `unpack()` 签名里的默认值（1.5.0 刻意保持不变，
  见 CHANGELOG「已知不一致」）。
- `sink.classify`：传给 `OutputSink` 的实参。`classify` 表示透传 `unpack` 参数；
  `False` 表示即使显式传 `classify=True` 也不分类。
- `progress_base`：`tick(i)` 回调 `progress(i + progress_base, total)`。
  源码按 `enumerate(..., 1)` 从 1 起迭代时取 `0`，从 0 起迭代时取 `1`。
- `progress_on_skip` / `progress_on_error`：被筛选跳过 / 单条目失败时是否推进进度。
  带 `*` 表示源码未显式传该参数，取 `OutputSink` 默认值 `False`。
- 写盘失败一律向上抛出，只有适配器显式捕获后调 `sink.fail()` 才记 `failed`。

## 逐适配器基线表

| 引擎 | 落盘点 | unpack.classify 默认 | sink.classify | progress_base | progress_on_skip | progress_on_error |
| --- | --- | --- | --- | --- | --- | --- |
| buriko | `src/unigal/engines/buriko/__init__.py#1` | True | classify | 1 | True | True |
| g00 | `src/unigal/engines/g00/__init__.py#1` | True | classify | 1 | True | False |
| keypak | `src/unigal/engines/keypak/__init__.py#1` | False | False | 1 | True | True |
| kif | `src/unigal/engines/kif/__init__.py#1` | False | False | 1 | True | True |
| kirikiri | `src/unigal/engines/kirikiri/__init__.py#1` | True | classify | 1 | True | False* |
| kirikiri | `src/unigal/engines/kirikiri/__init__.py#2` | True | classify | 1 | True | False |
| lac | `src/unigal/engines/lac/__init__.py#1` | False | False | 1 | True | True |
| ovk | `src/unigal/engines/ovk/__init__.py#1` | False | classify | 1 | True | True |
| owp | `src/unigal/engines/owp/__init__.py#1` | True | classify | 1 | True | True |
| pac | `src/unigal/engines/pac/__init__.py#1` | True | classify | 0 | False | True |
| pak | `src/unigal/engines/pak/__init__.py#1` | True | classify | 0 | False | True |
| reallive | `src/unigal/engines/reallive/__init__.py#1` | True | classify | 0 | False | True |
| renpy | `src/unigal/engines/renpy/__init__.py#1` | True | classify | 1 | True | False* |
| yuris | `src/unigal/engines/yuris/__init__.py#1` | True | classify | 1 | True | False* |

`kirikiri#1` 是 `.pimg` 块路径（`_unpack_pimg`），`#2` 是 `.xp3` 主提取路径
（`_extract_all`，含并发写盘）；两者的 `progress_on_error` 均为 `False`，
与 v1.4.6 一致。

## 迁移前后逐位不变的验证依据

- v1.4.6 中 `progress_on_error=False` 的三处：
  - `g00`：解码失败只记 warning、不计 `failed`、不推进进度；
  - `kirikiri#1`：`.pimg` 块解码失败只记 warning、不推进进度；
  - `kirikiri#2` / `renpy` / `yuris`：单条目提取失败记 `failed` 但不推进进度。
- v1.4.6 中 `progress_on_skip=False` 的三处（pac / pak / reallive）：
  迭代变量从 1 起，被筛选跳过的条目直接 `continue`，不回调 `progress`。
- 其余适配器的失败分支均调用 `progress(i + 1, total)`，对应 `progress_on_error=True`。
- 既有 `tests/test_sink.py` 锁定 `OutputSink` 单元测试契约，
  `tests/test_kirikiri_composites.py` 锁定派生落盘路径（刻意不迁入 sink）。

## 刻意不迁入 sink 的派生落盘

`_write_composites` / `_try_decode_tlg` / `_try_decode_pimg` 生成的文件名由解码
结果派生而非归档条目名，且存在「先写原文件、再决定是否删除、item 指向首个 PNG」
的耦合。1.5.1 为 `_write_composites` 补齐了与 `_try_decode_pimg` 一致的路径清洗
与去重护栏，具体见 `src/unigal/core/sink.py` 模块 docstring。
