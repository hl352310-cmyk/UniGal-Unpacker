# CatSystem2 KIF/INT 归档（灰色的果实 / GAMi 引擎）

## 结论：已支持

早期把 `:GAMi:` 标记的 64 字节 `direct.dat` 当归档，是**方向错误**——
它只是 GUID + 标记组成的密钥/配置文件。真正的归档是 **`.int`**，
即 CatSystem2 的 **KIF** 格式。

实测灰色的果实：config.int（8 条）、bgm.int（41 条 OggS）、
se.int（1173 条 WAV/OGG）、scene.int（282 条 CST）、
image.int（77964 条 HG3/ANM）全部解析，载荷魔数正确。

## 格式结构

```
0x00  char[4]  magic = "KIF\0"
0x04  u32      count
索引 count × 72 字节：
  0x00  u8[64]  文件名（加密时为 Beaufort 混淆）
  0x40  u32     offset
  0x44  u32     size
数据区
```

第一条索引是 `__key__.dat`（明文标记），其 **size 字段是 seed**。

## 解密链（无需游戏 exe）

| 步骤 | 算法 |
|---|---|
| Blowfish key | `MT19937(seed).rand()` 的 4 字节小端 |
| 索引 offset/size | `(offset+i, size)` 经 Blowfish ECB 解密 |
| 载荷 | Blowfish ECB 流解密 |
| 文件名 | Beaufort cipher，shift 由 MT(table_seed+i) 决定 |

**关键创新**：标准做法需要 V_CODE2（从游戏 exe 资源提取）派生
`table_seed` 才能解文件名。本目录缺主 exe，因此改为**逐条目暴力
52 个 shift**，用扩展名白名单（`.xml/.ogg/.hg3/.cst` 等）+ 可读性
评分选出正确文件名——实测准确，且完全不需要 exe。

另一个关键点：CatSystem2 的 Blowfish 把 8 字节块当作**两个小端
u32**（教科书是大端半字），需用小端视图实现；本项目内嵌纯 Python
实现，并在 pycryptodome 可用时自动加速（半字字节反转转换）。

## 使用

```bash
unigal unpack config.int -o out_dir
# 得到 nametable.csv / ADV.XML / startup.xml 等，内容正确
```

Python API：`KifAdapter` / `unigal.engines.kif.kif.parse_kif()`。

## 参考

- GARbro `ArcFormats/CatSystem/ArcINT.cs`（GPL）
- TriggersTools.CatSystem2 Wiki（KIF Archive / V_CODEs）
- UsefulUnpack `crates/int-core`（Rust，提供 MT19937 测试向量）
