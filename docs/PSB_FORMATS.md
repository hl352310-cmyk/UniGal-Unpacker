# PSB 容器格式与多版本支持（v1–v4）

PSB 是 M2 引擎的通用序列化容器（剧本 `.scn`、图片 `.pimg`、声音归档等）。
本文记录 `unigal.engines.kirikiri.psb` 已实现的格式细节、验证样本与已知边界，
面向维护者与格式研究者，不是用户文档。

实现与验证：

- 解析实现：`src/unigal/engines/kirikiri/psb.py`
- 多版本测试：`tests/test_psb_multiversion.py`（合成构造 + 真实样本 + 可选外部全量）
- 入库样本：`tests/data/psb_samples/`（CC0，见下文「样本」）

## 1. 头部

固定前缀 8 字节，其后是按版本增减的 u32 小端字段：

| 偏移 | 长度 | 字段 | 说明 |
|---|---|---|---|
| 0 | 4 | magic | `"PSB\0"`（压缩壳内也一定是 PSB） |
| 4 | 2 | version | u16，已支持 `1 / 2 / 3 / 4` |
| 6 | 2 | flags | u16，bit0=头部过滤，bit1=正文过滤 |
| 8 | 4×8 | 8 个基础偏移字段 | 见下表 |
| 40 | 4 | checksum | **v3+** 的头部 Adler-32 |
| 44 | 4×3 | extra_chunk_* | **v4+** 的额外块（B-stream）三字段 |

头部长度：v1 = 40、v2 = 40、v3 = 44、v4 = 56（`HEADER_SIZES`）。

### 字段表（从 @8 起）

| 字段 | 偏移 | v1 | v2 | v3 | v4 | 含义 |
|---|---|---|---|---|---|---|
| `header_length` | 8 | ✓ | ✓ | ✓ | ✓ | 头部长度；**v1 里兼作键名索引表偏移** |
| `key_names` | 12 | ✓ | ✓ | ✓ | ✓ | 键名表：v1 为字符串区偏移，v2+ 为 trie 起点 |
| `string_offsets` | 16 | ✓ | ✓ | ✓ | ✓ | 字符串偏移数组 |
| `string_data` | 20 | ✓ | ✓ | ✓ | ✓ | 字符串池（NUL 结尾） |
| `chunk_offsets` | 24 | ✓ | ✓ | ✓ | ✓ | 资源块偏移数组（相对 `chunk_data`） |
| `chunk_lengths` | 28 | ✓ | ✓ | ✓ | ✓ | 资源块长度数组 |
| `chunk_data` | 32 | ✓ | ✓ | ✓ | ✓ | 资源块数据区起点 |
| `entries_table` | 36 | ✓ | ✓ | ✓ | ✓ | 值树入口 |
| `checksum` | 40 | — | — | ✓ | ✓ | 头部校验和 |
| `extra_chunk_offsets` | 44 | — | — | — | ✓ | 额外块偏移数组 |
| `extra_chunk_lengths` | 48 | — | — | — | ✓ | 额外块长度数组 |
| `extra_chunk_data` | 52 | — | — | — | ✓ | 额外块数据区起点 |

字段命名取自 GMMan 的 PSB v4 规范并与 FreeMote `PsbHeader` 交叉核对。
未知版本（如 5+）报「不支持的 PSB 版本」。

### flags 与头部过滤流

- `flags & 1`（`FLAG_HEADER_FILTERED`）：@8 起的头部字段被 `filter_stream`
  逐字节异或。`filter_stream` 是 XorShift128 变体：初值
  `(123456789, 362436069, 521288629, key)`，每 4 字节轮转生成新的 32 位
  密钥字，小端逐字节 XOR；加解密同一函数。
- 实际文件里该标志**不完全可靠**：部分样本置位但头部其实是明文
  （历史上见过 `0x00010003`）。因此 `read_header` 的顺序是：先看原样字段
  是否落在文件内（跳过 `checksum`），不自洽才用 `key` 解，解后仍不自洽才
  报错。过滤头样本（如外部样本 `kamijo_ps4.psb`）需调用方提供 key。
- `flags & 2`（`FLAG_BODY_FILTERED`）：非流区整体被过滤。当前**明确报错**，
  未实现正文解密。

### 头部校验和

- v1 / v2：无校验和（字段表里也没有）。
- v3：`adler32(@8..@40)`，即 8 个基础字段按小端拼接。
- v4：`adler32(@8..@40 + @44..@56)`，额外块三字段参与、`checksum` 自身排除。

`compute_checksum(header)` 按上述规则重算；入库样本与外部样本的 v3/v4
校验和全量核对一致（0 不匹配）。

## 2. 键名表

值树对象的键是整数索引，索引指向键名表。

- **v1**：`@8 (header_length)` 处是键名偏移数组，`@12 (key_names)` 处是
  NUL 结尾的键名字符串区；`字符串起点 = key_names + 偏移`。
- **v2+**：`@12 (key_names)` 处依次是三张整数数组——字符偏移表 / trie 节点表 /
  键名根索引。按 FreeMote `LoadNames` 逆链还原：

  ```
  last = trie[root]
  while cur != 0:
      cur = trie[last];  real = last - offsets[cur];  last = cur
      收集 real 字节，最后反转顺序拼成 UTF-8 字符串
  ```

样本实测：`v1_demo.scn` 的前 4 个键名为 `pan / env / hash / wait`，
`v3_pimg_config_message.pimg` 解出 `width=1920, height=1080` 与 6 个图层名。

## 3. 字符串表与资源块表

- **字符串表**：`@16` 偏移数组（相对 `@20 string_data` 池），值为 NUL 结尾
  UTF-8；值类型 `0x15–0x18` 用索引引用，解析后为 `str`。
- **资源块表**：`chunk_offsets` 相对 `chunk_data` 基址，与 `chunk_lengths`
  等长；首块偏移恒为 0，末块正好收尾。块间可能有对齐填充，因此
  `sum(lengths) ≤ 文件尾 - chunk_data`（实测 `v2_sound_xwma.psb` 差 2 字节、
  `v3_pimg_config_message.pimg` 差 109 字节，其余样本相等）。
- **额外块**（v4）：`extra_chunk_*` 三字段同构，值类型 `0x22–0x25` 引用，
  解析为 `PsbResource(..., extra=True)`。

`PsbResource` 是 `bytes` 子类，直接存块字节，另带 `index`（块号）与
`extra`（是否 v4 额外块）属性。

## 4. 整数与整数数组编码

```
值 b 的首字节 < 0x0C  ->  它本身就是数值
否则首字节为 0x0C + n ->  后接 n 字节小端整数（n = 1..8）

整数数组:
[0x0C+n][count: n 字节小端][width_mark: u8][count 个定宽小端整数]
width = width_mark - 0x0C
```

首字节同时表达 count 的宽度：`0x0D` 表示 count 占 1 字节（≤255 项），
`0x0E` 表示占 2 字节（实测 128 层的大 CG 用 `0x0E`）；`0x0C` 表示空数组
（后仍有一个 width 字节）。

## 5. 值类型码

| 类型码 | 名称 | 解析结果 |
|---|---|---|
| `0x00` / `0x01` | None / Null | `None` |
| `0x02` / `0x03` | False / True | `bool` |
| `0x04` | NumberN0 | `0` |
| `0x05–0x0C` | NumberN1..N8 | 1–8 字节小端整数 |
| `0x0D–0x14` | ArrayN1..N8 | 定宽整数数组（首字节本身编码 count 宽度） |
| `0x15–0x18` | StringN1..N4 | 字符串表索引 → `str` |
| `0x19–0x1C` | ResourceN1..N4 | 资源块索引 → `PsbResource` |
| `0x1D` | Float0 | `0.0` |
| `0x1E` | Float | f32 LE |
| `0x1F` | Double | f64 LE |
| `0x20` | List | 偏移数组 + 值区 → `list` |
| `0x21` | Objects | v2+：键索引数组 + 值偏移数组 + 值区；v1：偏移数组 + 值区里「键索引 token + 值」成对 → `dict` |
| `0x22–0x25` | ExtraChunkN1..N4 | v4 额外块索引 → `PsbResource(extra=True)` |

v1 对象里键的 token 通常是 `0x11–0x14`（KeyNameN1..N4，索引指向键名表），
少数写出端直接用 `0x05–0x08`（NumberN1..N4）；两种都接受。键索引超出键名表
时回退为字符串 `"#索引"`，不中断解析。

## 6. 压缩壳（Shell）

**`mdf` 不是 PSB v2**，而是套在 PSB 外面的 M2 压缩壳（旧笔记的勘误）：

```
mdf (小写)   [4..8) 原始大小(u32)  [8..) zlib 流  [尾 4B 原始数据 Adler-32]
PSZ          [4..8) 压缩后大小    [8..12) 原始大小(u32) [12..16) 0 [16..) zlib 流
```

- `unwrap_shell` 剥壳，`read_header` / `parse_psb` / `parse_tree` /
  `parse_value_at` / `parse_document` 都自动先剥壳；非壳数据原样返回。
- 支持：明文 zlib 的 `mdf` / `PSZ`（入库 `mdf_v4_e00.psb` 即壳内 PSB v4）。
- 不支持：MT19937 加密的 `.m` 壳（按游戏生成密钥，去壳报 `zlib` 错误）、
  `mfl`（FastLZ）、`mxb` 壳（报「不是 PSB 容器」）。

## 7. 接口分层

- **骨架 / 兼容层**（`.pimg` 图层解析走这层，返回值保持历史形状）：
  `read_header` / `parse_psb` / `parse_tree` / `parse_value_at`
- **完整语义层**：`parse_document(data, *, key=0) -> PsbDocument`，返回
  `header` / `key_names` / `strings` / `root`；`root` 为 `dict`（键为真实
  键名），也可能是 `list`（ArrayRoot 变体，样本 `v3_array_root.psb`）。
- 辅助：`compute_checksum` / `filter_stream` / `read_key_names` /
  `read_strings` / `unwrap_shell` / `is_shell`。

## 8. 样本与验证

### 入库样本（`tests/data/psb_samples/`，CC0）

来源 `Dual-Vector-Foil/FreeMote.Samples`
（commit `5c23b060795a5b5d5fd90d47dc538bd2ecd9bc38`，CC0 1.0），共 11 个、
约 573 KB，清单与 SHA-256 见 `MANIFEST.json`：

- v1：`v1_demo.scn`
- v2：`v2_sound_at9.psb`、`v2_sound_xwma.psb`
- v3：`v3_array_root.psb`、`v3_sound_nxopus.psb`、`v3_pimg_config_message.pimg`
- v4（经 mdf 壳）：`mdf_v4_e00.psb`
- 错误路径：`mdf_enc_config_info.psb`、`mdf_enc_fileinfo.psb`（加密壳应报错）、
  `mfl_e_viewer.psb`、`mxb_scenario_info.psb`（不支持的壳应报错）

### 外部样本（可选，不随仓库分发）

设置环境变量 `UNIGAL_PSB_SAMPLES` 指向 FreeMote.Samples 克隆目录后，
`TestExternalFreeMoteSamples` 会全量解析：≥30 个样本成功、版本覆盖
`{1, 2, 3, 4}`、v3/v4 校验和 ≥15 个一致。已知 5 个失败项（`_EXTERNAL_KNOWN_FAILURES`）：

| 样本 | 原因 |
|---|---|
| `archive/[umd_root]fileinfo.psb.m` | MT19937 加密 mdf 壳 |
| `archive/config_info.psb.m` | MT19937 加密 mdf 壳 |
| `archive/config_body.bin` | MT19937 加密 mdf 壳 |
| `sound_archive/[ogg][wav][and]game.psb.m` | MT19937 加密 mdf 壳 |
| `motion/[RGBA4444_SW][ps4]kamijo_ps4.psb` | 头部过滤且无密钥 |

### 本机真实 pimg（可选，`UNIGAL_SAMPLE_ROOT_PIMG`）

`TestRealPimgSemantic` 对目录内 `.pimg` 全量 `parse_document`，检查版本 3、
`width` / `height` / `layers` 键与图层名落在资源块名表中。实测已入库样本 +
本机 50 个 pimg 全部通过（单个 0.2 s ~ 1 s）。

## 9. 已知边界

- MT19937 加密壳、`mfl` / `mxb` 壳不支持。
- `FLAG_BODY_FILTERED` 未实现正文解密。
- 头部过滤文件必须由调用方通过 `key` 参数提供密钥；无 key 时明确报错。
- v5+ 头部未知字段拒绝解析（不猜测布局）。
