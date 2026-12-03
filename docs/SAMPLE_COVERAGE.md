# 真实样本覆盖表（2026-12-03）

由 `python tools/audit_all_samples.py D:/sample_audit.json` 生成。
只读取索引（`list_entries`），不解包内容、不含版权素材。

## 总结

- **9458 个封包识别成功**，条目总数 **443322**，解析错误 **0**
- 覆盖 **31 个游戏/目录**，**11 种引擎**
- **18 个加密包**（hash 名条目）：千恋万花 16 + 汉化补丁 2，
  均为 SenrenCxCrypt，用 `xp3filter.tjs` 密钥可解（见 1.4.3 修复）
- 另有 92 个按扩展名纳入但未被识别的文件，抽查确认是**非归档**：
  - 11 个 `.ypf` 是 MPEG-2 视频（文件头 `00 00 01 BA`，Erewhon）
  - 大量 `.dat` 是存档/配置（`save/` 目录）、`.int` 是配置
  - 4 个 SPRB 的 `.g00` 文件头 `02 80 07 xx`，非标准 G00（视频？）
  - 这些不是解包器的缺陷

## 按游戏/目录

| 游戏/目录 | 封包 | 条目 | 引擎 | 加密 |
|---|---:|---:|---|---|
| (無修正ゲーム) 千恋万花 中国語版 | 16 | 50768 | kirikiri | 16 |
| Amairo Chocolate | 20 | 5180 | buriko | |
| IC | 7 | 8923 | lac, pak | |
| Sanoba Witch | 15 | 48115 | kirikiri | |
| WHITE ALBUM2 | 10 | 43106 | lac, pak | |
| WHITE ALBUM2 Special Contents 汉化补丁 | 3 | 726 | pak | |
| bgm | 68 | 68 | owp | |
| bin | 2 | 2910 | kif | |
| files | 6 | 88 | keypak | |
| font_win32_1280 / 1920 | 12 | 162 | keypak | |
| fontzc_win32_1280 / 1920 | 8 | 100 | keypak | |
| g00 | 8759 | 8759 | g00 | |
| image | 17 | 3589 | keypak | |
| koe | 413 | 42524 | ovk | |
| music | 2 | 46 | keypak | |
| pac | 17 | 24297 | yu-ris | |
| se | 2 | 239 | keypak | |
| voice | 5 | 17352 | keypak | |
| 【KRKR】灰色幻影扳机vol.1 | 3 | 9032 | kirikiri | |
| 【PC硬盘】白色相簿2 Special Contents | 12 | 8018 | lac, pak | |
| とける風花とシロうさぎ kr | 6 | 6809 | kirikiri | |
| グリザイアの果実 | 21 | 109389 | kif | |
| 原版备份 | 1 | 4 | kirikiri | |
| 妹的圣域 | 6 | 6001 | kirikiri | |
| 心愿屋汉化1.2修正 | 1 | 169 | kirikiri | 1 |
| 正式汉化补丁 | 1 | 341 | kirikiri | 1 |
| 汉化补丁备份 | 1 | 406 | kif | |
| 甜蜜女友1Perfect Edition+ | 21 | 23257 | kif | |
| 邻家天使 椎名真昼1.1修复版krkr | 3 | 22944 | kirikiri | |

## 待查（有样本但非归档/未支持）

- Erewhon `.ypf`：MPEG-2 视频，不该当归档解。

## 已解决：SPRB 的 4 个 `.g00`（2026-12-03）

原先列为"未知格式"，实为**项目已支持的 g00 type 2**（多区域 RGBA 长图），
`decode_g00()` 本来就能解。卡点只是 `is_g00()` 的硬高度上限 `h > 8192`
误杀了合法的竖向滚动片尾图。

字段结构（type 2，字节级验证）：

| 偏移 | 类型 | 字段 |
|---|---|---|
| 0 | u8 | type = 0x02 |
| 1 | u16 | width |
| 3 | u16 | height（可远超 8192） |
| 5 | u32 | region_count |
| 9 | region[] × 24B | 6×int32: x1,y1,x2,y2,ox,oy（竖向条带） |
| 9+24n | u32 | compressed_size |
| 9+24n+4 | u32 | uncompressed_size |
| … | | LZSS 压缩块 |

自洽校验：`region_count × 2000 == height`；`compressed_size == 文件大小 - (9+24n)`。

修复：`is_g00()` 把 `h > 8192` 换成 `w * h > 100_000_000`（总像素上限），
既放行 1920×28000 等合法长图，又限制画布内存（type2 需 `w*h*4` 字节）。
验证：SPRB/g00 全目录 8228 个 `.g00/.g01` 全部通过、0 误判；
4 个片尾图均解出有效 PNG（1920×28000 / 18000 / 16000）。

CI 护栏：`tests/test_g00_type2.py::TestPixelCapGuard` 用纯合成头部覆盖
放行/拒绝/边界（含 `>` 与 `>=` 的语义钉死），不依赖真实文件。
