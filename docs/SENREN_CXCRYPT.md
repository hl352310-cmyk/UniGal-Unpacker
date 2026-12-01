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

`cxdec_tjs.py` 是该 TJS 脚本的 Python 移植。

**当前进度**：data.xp3 上约 **81%** 条目通过 adler32 校验（500 条抽样
407 条通过）。全部条目都能解出合理的 `TJS2100` / `fe fe 01 ff fe`
（Kirikiri KSD）头，说明算法主体正确。

已对照 TJS 源码修正的关键笔误（成功率从 37% → 81%）：
- `PUSH` 压的是 `reg2` 不是 `reg`
- `SHR_REG` / `SHL_REG` 掩码是 `& 0xF` 不是 `& 0x1F`

已验证但**不成立**的假设（改了反而下降，已回退）：
- key8/key9/key1 用有符号算术右移：353/500（更差）
- INTERLACE 用 TJS 原式的有符号形式：391/500（更差）
- 用 double 精度模拟 `xcode_rand` 的乘法：1/200（更差）

剩余 ~19% 失败与文件大小无关（小文件也有失败），定位到部分 seed 的
xcode 生成/执行深层语义差异，疑似 Kirikiri TJS 对
`1103515245 * seed`（超 2^53）的 int32 截断行为。

**该模块标记为实验性，不要用于生产解包。**

## 建议

若需要完整解包千恋万花：
1. 用 GARbro GUI 直接打开（它对 SenrenCxCrypt 有完整支持）
2. 或继续对照 GARbro `KiriKiriCx.cs` / `YuzCrypt.cs` 精修 `cxdec_tjs.py`
3. 文件名表恢复已可独立使用，可先还原可读文件名
