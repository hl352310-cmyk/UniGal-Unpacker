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

- SPRB `g00/ef_staffroll*.g00`：文件头 `02 80 07 xx`，非标准 G00，
  可能是动画/视频资源。有需求再查，不盲目投入。
- Erewhon `.ypf`：MPEG-2 视频，不该当归档解。
