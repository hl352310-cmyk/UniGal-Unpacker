# API 稳定性与迁移指南

## API 承诺（当前 1.7.1）

核心 API 自 0.5.0 **冻结**，1.0.0 起升级为 SemVer 承诺：破坏性变更只在大版本发生。
当前版本 **1.7.1**。新增引擎适配器（导出新名字）属于向后兼容扩展，不算破坏冻结：

> **1.6.0 行为变更提示**：公共 API 签名未变，但 13 个引擎的 `classify` 默认值、
> 进度回调与失败计数语义已统一（见 `docs/SINK_CONTRACT.md`）。依赖旧引擎差异的
> 调用方需按迁移指引调整（如显式传 `classify=False`）。
>
> **1.7.1 兼容性**：公共 API 未变。`xp3.Xp3Entry` 新增 `flags` 字段（默认 0，
> 向后兼容）；HXV4 无密钥时条目从「写出密文」改为「跳过 + 警告」——依赖
> 旧行为的调用方（不应存在）需传 `key`。
>
> **1.7.0 兼容性**：公共 API 未变。内部模块新增
> `unigal.engines.kirikiri.psb.parse_document`（v1–v4 完整语义解析）与
> `unwrap_shell` / `is_shell` / `filter_stream` / `compute_checksum` /
> `read_key_names` / `read_strings`（均属「不承诺稳定的内部函数」），
> `.pimg` 对 MDF/PSZ 压缩壳透明解析；`tools/hxv4_program.py` 为仓库工具脚本，
> 不在包 API 内。

### 冻结的公共 API

从 `unigal` 顶层导入的这些名字，在 0.1.x 内不会删除或改签名：

```python
from unigal import (
    Orchestrator, default_registry, EngineRegistry, EngineAdapter,
    ArchiveEntry, ResourceItem, ResourceKind, UnpackResult,
    Capability, UnpackerError, UnknownEngineError,
    KirikiriAdapter, YuRisAdapter, RenPyAdapter, RealLiveAdapter,
    PakAdapter, PacSignedAdapter, BurikoAdapter, G00Adapter, KeyPakAdapter, KifAdapter, LacAdapter, OvkAdapter, OwpAdapter, __version__,
)
```

`Orchestrator` 的方法签名：

```python
orch.unpack(archive_path, output_dir=None, *, classify=True, progress=None,
            key=None, report=False, engine=None, include=None, exclude=None,
            debug_layers=False, debug_boxes=False) -> UnpackResult

orch.unpack_many(archive_paths, output_base=None, *, classify=True,
                 progress=None, key=None, report=False, engine=None,
                 include=None, exclude=None) -> list[UnpackResult]

orch.list_entries(archive_path, *, engine=None, key=None) -> list[ArchiveEntry]

orch.resolve_adapter(path, engine=None) -> EngineAdapter
```

注意 `include` / `exclude` 这里是通配符模式列表（字符串），
和底层的 `FilterSpec` 对象不是一回事——传 `FilterSpec` 给引擎适配器的
`unpack(filters=...)`，传字符串列表给编排器。

`EngineAdapter` 子类接口（`unpack` / `can_handle` / `list_entries`）稳定。
自定义适配器继续按 README「如何添加新引擎」实现即可。

`UnpackResult` 的字段：`archive_path` / `engine_name` / `items` / `output_dir`
/ `warnings` / `skipped` / `failed` / `layers_debug`，以及 `total` /
`count_by_kind()` / `to_dict()`。

### 不承诺稳定的部分

- `unigal.engines.*` 子模块的内部函数（`psb.parse_tree` / `tlg.decode_tlg6` /
  `nsa.parse_nsa` 等）——这些是引擎实现细节，可能随格式理解深化而调整
- CLI 的 `--debug-*` 参数是调试用途，不保证跨版本兼容
- GUI 的内部控件对象名
- `ResourceKind` 枚举会**增加**新值，但不会删除或改名（调用方用 `is` 判断时要注意用 `in` 兼容新值）

## 从 0.0.x 迁移到 0.1.0

如果你用过更早的内部版本：

| 旧写法 | 新写法 |
|---|---|
| `from unigal.core import UnpackResult` | `from unigal import UnpackResult`（仍可用，但推荐顶层）|
| `orch.unpack(path, out, debug=True)` | `orch.unpack(path, out, debug_layers=True, debug_boxes=True)` |
| 自己遍历 `Path.rglob("*.xp3")` 逐个解 | `orch.unpack_many(...)`，自带单封包容错 |
| 直接读 `result.items` 猜分类 | `result.count_by_kind()` 或 `item.kind` |
| 手工拼接报告 JSON | `report=True` 自动写 `unigal-report.json` |

## 版本策略

- **0.1.x**：修 bug、补样本、加可选引擎，不改冻结 API
- **0.2.0**：新增加密支持与新引擎；如必须改 API，会先发 0.1.x 迁移警告
- **1.0.0**：API 冻结升级为 SemVer 承诺，破坏性变更只在大版本发生

当前版本见 `unigal.__version__` 与 `CHANGELOG.md`。
第三方代码归属与独立衍生声明见 [`THIRD-PARTY-NOTICES.md`](../THIRD-PARTY-NOTICES.md)。
