# RealLive OVK 语音归档

## 结论：已支持（第 11 个引擎 `ovk`）

OVK 是 RealLive 引擎（Key 社 / CLANNAD 等）的语音容器。
本地样本库 413 个 `.ovk` / 42524 条目，100% 解析，载荷魔数全部 `OggS`。

## 格式结构

```
0x00  u32       count
0x04  count×16  索引：
    u32  size
    u32  offset
    u32  sound_id
    u32  unknown
数据区：连续的 OGG Vorbis 流（未压缩）
```

归档**不存文件名**——游戏脚本用 `(ovk 文件名, sound_id)` 定位语音。
本实现按 `{归档名}#{sound_id:05d}.ogg` 命名（与 GARbro 一致）。

## 使用

```bash
unigal unpack z0002.ovk -o out_dir
# 得到 z0002#00036.ogg 等
```

Python API：`OvkAdapter` / `unigal.engines.ovk.ovk.parse_ovk()`。

## 参考

- GARbro `ArcFormats/RealLive/ArcOVK.cs`（MIT）
- 同格式的 `.nwk` 变体（NWA 音频，12 字节索引）暂未支持
