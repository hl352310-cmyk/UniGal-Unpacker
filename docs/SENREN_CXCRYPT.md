# 千恋万花（SenrenBanka）加密机制判别报告

## 结论

千恋万花使用 **SenrenCxCrypt**（柚子社的经典 Cxdec 变体），与 HXV4 是两套机制。

判据：
- XP3 索引含 `sen:` chunk（不是 `Hxv4`）
- 条目 `name` 是 32 位 hex，条目 `adler32` 就是文件名表的 hash key
- 游戏自带 `解密补丁备份/xp3filter.tjs`，内含完整 Cxdec 解密脚本

## 已确认可用

### 文件名表恢复（100% 可靠）

`sen:` chunk 结构：
```
offset(u64) + unpacked_size(u32) + compressed_size(u32)
```
指向 zlib 压缩的 `hnfn` 记录表：`entry_size(i64) + hash(u32) + name_len(u16) + UTF-16LE name`。

实测：data.xp3 恢复 **1113 条**文件名，例如
`0x70440946 -> AppConfig.tjs`、`0x9a35b247 -> fgimage/白狗a_info.txt`。

API：`unigal.engines.kirikiri.senren_names.find_names_descriptor()` / `recover_names()`

### 解密参数

从 `xp3filter.tjs` 提取的完整 scheme：
```
boundary(hash) = (hash & 0x134) + 0x736
control_block  = 4096B ECB（load_tjs_key_file 可加载）
xcode VM       = 128 个 seed，每 seed 生成一段字节码
hash           = entry.adler32
key8/9/10      = ret[0] >> 8 / >> 16 / & 0xFF（TJS 脚本顺序）
```

## 未完成：内容解密

`cxdec_tjs.py` 是该 TJS 脚本的 Python 移植，但**精度不足**：
在 data.xp3 上约 40-50% 条目能通过 adler32 校验，
部分条目能解出正确的 `TJS2100` / `fe fe 01 ff fe`（Kirikiri KSD）头，
说明算法方向正确，但 TJS 的 double 整数语义与 xcode VM 边界行为
仍有细微差异。

已排查并修正的语义：
- `xcode_rand` 的 `seed >> 16`（逻辑右移）
- `SHR_REG` 的算术右移与 `& 0xF`
- `PUSH`/`POP` 的 reg/reg2 角色
- `INTERLACE` 的位运算顺序

待继续排查：Kirikiri TJS 运行时对大整数的精确截断行为
（整数乘法 `1103515245 * seed` 超过 2^53 时的精度）。

**该模块标记为实验性，不要用于生产解包。**

## 建议

若需要完整解包千恋万花：
1. 用 GARbro GUI 直接打开（它对 SenrenCxCrypt 有完整支持）
2. 或继续对照 GARbro `KiriKiriCx.cs` / `YuzCrypt.cs` 精修 `cxdec_tjs.py`
3. 文件名表恢复已可独立使用，可先还原可读文件名
