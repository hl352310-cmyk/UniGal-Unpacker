# LAC\0 音频归档（白色相簿2）

## 结论：已支持（9 个归档 / 52378 条目）

白色相簿2 的 `BGM.PAK` / `SE.PAK` / `VOICE.PAK` 使用无压缩的 `LAC\0` 容器。

早期 ROADMAP 写"本地无样本"是**扫描不彻底**——实际有 9 个唯一归档
（18 个路径含硬链接重复计数），共 52378 条目：

| 归档 | 条目数 | 载荷格式 |
|---|---|---|
| BGM.PAK ×3 | 57 / 108 / 140 | Ogg Vorbis (`OggS`) |
| VOICE.PAK ×3 | 2932 / 7271 / 38736 | Ogg Vorbis (`OggS`) |
| SE.PAK ×3 | 830 / 1132 / 1172 | PCM WAV (`RIFF`) |

## 格式结构

```
文件头（8 字节）
  0x00  char[4]  magic = "LAC\0" (4C 41 43 00)
  0x04  u32      count

索引区（count × 40 字节）
  0x00  u8[32]   name_raw  — 有效字节 XOR 0xFF，
                            尾部填充是原始 0x00
  0x20  u32      size
  0x24  u32      offset    — 文件绝对偏移

数据区：连续未压缩载荷（OGG / WAV）
```

**两个易错点**：
1. 文件名解码必须先找原始字节里的第一个 `0x00` 确定长度，
   再只对前 n 字节 XOR 0xFF（因为 `0x00 ^ 0xFF = 0xFF`）
2. 索引里是 **size 在前、offset 在后**（不是常见的 offset 在前）

## 使用

```bash
unigal unpack BGM.PAK -o out_dir
# 输出 BGM_001_A.OGG 等原始音频
```

Python API：`lac.parse_lac(data)` / `lac.extract(data, entry)`。

## 参考

- aigcdaily.cn《白色相簿2 中的 PAK 文件解包》
- codescv/wa2port `docs/reverse-engineering.md` §2.3 `LacArchive.kt`
- 数据由 `OggS`/`RIFF` 魔数抽查验证（首/中/尾条目）
