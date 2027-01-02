# 真实样本覆盖表（2026-12-03）

由 `python tools/audit_all_samples.py out.json` 生成（样本根可用环境变量
`UNIGAL_SAMPLE_ROOT` / `UNIGAL_SAMPLE_ROOT_2` 指定）。
只读取索引（`list_entries`），不解包内容、不含版权素材。
为保护来源，下表已**去标识化**：样本以「样本 A…J」等代号表示，
条目数给量级区间。

## 总结

- **九千余个封包识别成功**，条目总数**四十余万**，解析错误 **0**
- 覆盖 **三十余个游戏/目录**，**11 种引擎**
- **18 个加密包**（hash 名条目）：样本 A 16 个 + 汉化补丁 2 个，
  均为 SenrenCxCrypt（机制名，社区沿用的代号，与具体作品无关），
  用 `xp3filter.tjs` 密钥可解（见 1.4.3 修复）
- 另有 92 个按扩展名纳入但未被识别的文件，抽查确认是**非归档**：
  - 11 个 `.ypf` 是 MPEG-2 视频（文件头 `00 00 01 BA`）
  - 大量 `.dat` 是存档/配置（`save/` 目录）、`.int` 是配置
  - 样本 D 的 4 个 `.g00` 文件头 `02 80 07 xx`，非标准 G00（视频？）
  - 这些不是解包器的缺陷

## 按样本/目录（去标识化）

| 样本/目录 | 封包数 | 条目数量级 | 引擎 | 加密 |
|---|---:|---|---|---|
| 样本 A | 十余个 | 约 5 万 | kirikiri | 16 |
| 样本 I | 二十个 | 约 5 千 | buriko | |
| 样本 E | 不足十个 | 约 9 千 | lac, pak | |
| 样本 B | 十余个 | 约 5 万 | kirikiri | |
| 样本 E | 十余个 | 约 4 万 | lac, pak | |
| 样本 E（补丁） | 数个 | 不足千 | pak | |
| 样本 E（特别版） | 十余个 | 约 8 千 | lac, pak | |
| 样本 J | 十余个 | 约 2 万 | yu-ris | |
| 样本 F | 二十余个 | 约 11 万 | kif | |
| 样本 D | 6 个 | 约 7 千 | kirikiri | |
| 样本 G | 数个 | 约 9 千 | kirikiri | |
| 样本 H | 数个 | 约 2 万 | kirikiri / kif | |
| 其余零散样本与子目录 | 数十个 | 约 10 万 | kirikiri / kif / keypak | 2 |
| 音频子目录（bgm 等） | 数十个 | 数十 | owp | |
| 语音子目录（koe 等） | 四百余个 | 约 4 万 | ovk | |
| 字体/图像/声音子目录 | 数十个 | 约 2 万 | keypak | |
| G00 子目录（g00） | 八千余个 | 八千余个 | g00 | |

## 待查（有样本但非归档/未支持）

- 某商业作品的 `.ypf`：实为 MPEG-2 视频，不该当归档解。
- 某 SiglusEngine 作品的 `.omv`（94 个，约 1.43 GB）：Siglus 视频容器，
  内含完整的 Ogg Theora 码流（结构 94/94 通过、抽样 2387 页 CRC 全对），
  不是归档；`.dbs`（26 个）为同引擎的数据表（高熵，非容器）。详见
  `docs/SIGLUS_MEDIA.md`。
- `docs/NEXT_SESSION.md` 旧记录里的「PSB v2 (`MDF\0`)」经 FreeMote 文档
  澄清：`mdf\0` 是 M2 DeFlate **压缩壳**而非 PSB 版本，1.7.0 已支持剥壳
  （见 `docs/PSB_FORMATS.md` 与 `psb.unwrap_shell`）。
- **PSB 样本已补齐（1.7.0）**：从 CC0 公开仓库 `FreeMote.Samples` 挑选
  11 个小样本入库 `tests/data/psb_samples/`（约 573 KB，清单
  `MANIFEST.json`），覆盖 PSB v1 / v2 / v3 / v4（v4 经 mdf 壳）、加密壳与
  mfl / mxb 壳错误路径、ArrayRoot 根数组、pimg 资源复用；`psb.parse_document`
  实现 v1–v4 完整语义解析。外部全量样本（`UNIGAL_PSB_SAMPLES`）31 成功 /
  5 白名单失败（4 个 MT19937 加密 mdf 壳 + 1 个过滤头无密钥），本机真实
  pimg 50 个全部通过。细节与边界见 `docs/PSB_FORMATS.md`。

## 已解决：样本 D 的 4 个 `.g00`（2026-12-03）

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
验证：样本 D 的 g00 全目录八千余个 `.g00/.g01` 全部通过、0 误判；
4 个片尾图均解出有效 PNG（1920×28000 / 18000 / 16000）。

CI 护栏：`tests/test_g00_type2.py::TestPixelCapGuard` 用纯合成头部覆盖
放行/拒绝/边界（含 `>` 与 `>=` 的语义钉死），不依赖真实文件。
