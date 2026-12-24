# Cxdec TJS 变体（SenrenCxCrypt）加密机制判别报告

> 机制名说明：**SenrenCxCrypt** 是社区沿用的机制代号，与具体作品无关；
> 本文只描述机制本身，不涉及任何具体游戏。

## 结论

部分商业作品使用 **SenrenCxCrypt**（经典 Cxdec 的 TJS 脚本变体），
与 HXV4 是两套机制。

判据：
- XP3 索引含 `sen:` chunk（不是 `Hxv4`）
- 条目 `name` 是 32 位 hex，条目 `adler32` 就是文件名表的 hash key
- 游戏目录自带 `xp3filter.tjs`，内含完整 Cxdec 解密脚本

## 已确认可用

### 文件名表恢复（100% 可靠）

`sen:` chunk 结构：
```
offset(u64) + unpacked_size(u32) + compressed_size(u32)
```
指向 zlib 压缩的 `hnfn` 记录表：`entry_size(i64) + hash(u32) + name_len(u16) + UTF-16LE name`。

实测：可从样本重新恢复出千余条可读文件名，如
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

## 内容解密（已支持）

`cxdec_tjs.py` 是该 TJS 脚本的 Python 移植。

**状态：已完整支持**。样本集内全部加密 XP3 包通过 adler32 校验
（data.xp3 / voice.xp3 / patch / bgm 等），并自动恢复可读文件名。

### 使用方法

```bash
unigal unpack data.xp3 --key-file xp3filter.tjs -o out_dir
```

`--key-file` 接受游戏自带的 `xp3filter.tjs`，自动提取 ECB 并解密。
Python API：`key="xp3filter.tjs"` 或 `key=CxdecTjs(ecb)`。

### 最终修正的 5 处语义（从大面积校验失败到全部通过）

1. `PUSH` 压 `reg2` 不是 `reg`
2. `SHR_REG` / `SHL_REG` 掩码 `& 0xF` 不是 `& 0x1F`
3. `XOR_VAL` 结果必须 `& U32`（TJS ToInt32）
4. `SHR_REG` 用**逻辑右移** `>>>`，不是算术右移
5. RNG 用**精确整数乘法**（tjs_int 32 位），不是 double

### 定位方法

用 Node.js 写了独立的 `tools/tjs_reference.js`（严格按 xp3filter.tjs
逐行翻译，BigInt 模拟 tjs_int 乘法），与 Python 版交叉验证。
JS 版几乎全部命中而 Python 版大量偏少，差异精确定位到上述第 3、4 项。

### 已排除的假设（保留供参考）

- key8/key9/key1 用有符号算术右移：多数条目校验失败
- INTERLACE 用有符号形式：多数条目校验失败
- double 精度模拟 RNG：几乎全部校验失败（JS Number 的 double 乘法与 TJS 的
  tjs_int 整数乘法不同）
- GARbro CxEncryption 实现：绝大多数条目校验失败（EmitBody 结构与本游戏脚本不兼容）

## 与 GARbro 的分工

GARbro 的 SenrenCxCrypt 实现使用固定的 scheme 常量；本实现直接读取
游戏自带的 `xp3filter.tjs`，因此可适配脚本参数不同的其他作品。
文件名表恢复（`senren_names.py`）在解包时自动应用。
