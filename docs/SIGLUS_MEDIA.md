# SiglusEngine 的 `.omv` / `.dbs`（非归档，已查明）

`docs/NEXT_SESSION.md` 曾把这两类文件记为「未实现」。实测确认它们**不是归档**，
不属于解包器的目标；这里记录证据与结论，避免后续重复投入。

样本：`Summer Pockets Reflection Blue`（SiglusEngine）的 `mov/` 与 `dat/` 目录。

## `.omv`：SiglusEngine 视频容器（内嵌 Ogg Theora）

- 规模：94 个文件、约 1.43 GB；所有文件头前 8 字节一致：`a8 00 00 00 01 01 00 00`
- 头部偏移 `44` / `48` 为画幅宽高：`0x780` × `0x438` = 1920 × 1080
- 从**首个 `OggS`** 起直到文件尾是一段**完整、合法的 Ogg 页序列**：
  - 94/94 文件页结构解析成功，且最后一页恰好结束在 EOF（无剩余、无截断）
  - 抽样校验 2387 个 Ogg 页的 CRC32（Ogg 专用多项式 `0x04C11DB7`）全部通过
  - 首个 Ogg 页 payload 均以 `\x80theora` 开始（Theora 3.2.1 标识头）
- 首个 `OggS` 的偏移随文件在 `820` ~ `576084` 之间变化，前缀是变长索引表
- 结论：`.omv` = 自定义头 + 索引 + 明文 Ogg 码流。**不是归档，也不是简单 XOR 加密**

### 提取方法（如确需视频本身）

`OggS` 字节偏移之后的全部字节另存为 `.ogv` 即为有效 Ogg 文件：

```python
from pathlib import Path

raw = Path("ED01.omv").read_bytes()
start = raw.index(b"OggS")
Path("ED01.ogv").write_bytes(raw[start:])
```

`unigal` 不内置该提取：它是单个媒体容器、不是归档，和「从游戏封包里取出
资源」的目标不同（真正需要的是 SiglusEngine 的 `Scene.pck`，当前不在支持
引擎列表内）。

## `.dbs`：SiglusEngine 游戏数据表（非归档）

- 规模：26 个；文件名如 `cg_info.dbs`、`music_info.dbs`、`sfight_*.dbs`
  （乒乓球小游戏配置），并带 `_cn` / `_gbk` 本地化变体
- 文件头 4 字节 `01 00 00 00`，其后字节熵约 7.5 ~ 7.7 bit/byte（近压缩/加密数据）
- `zlib`（含 raw deflate 与 gzip）在任意偏移解压失败，无 PNG/JPEG/Ogg 等容器 magic
- 同名的原版 / `_cn` / `_gbk` 变体**前 2382 字节完全相同**（共享索引段），
  差异集中在字符串区 → 是带编码变体的结构化数据表
- 结论：游戏数据文件，不是容器；如需解码属于 SiglusEngine 数据格式研究，
  与归档解包无关

## 复现校验要点

- `.omv`：`raw.index(b"OggS")` 后按 Ogg 页头（27 字节 + `page_segments` 段表）
  顺序遍历到 EOF，逐页重算 CRC（计算时把页头 CRC 字段清零）
- `.dbs`：直接看文件头与熵、尝试 `zlib.decompressobj(-15/15/31)`
