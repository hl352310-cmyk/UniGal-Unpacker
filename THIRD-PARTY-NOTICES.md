# 第三方代码与衍生作品声明

本项目整体以 **MIT** 许可证发布（见 [`LICENSE`](LICENSE)），但下列文件/文档
包含对 GPL 系开源实现的独立参考或衍生，**MIT 许可证不覆盖它们**。
如果你需要再分发或修改这些文件，请同时遵守对应上游的许可证。

## 独立衍生（MIT 不覆盖）

| 本项目文件 | 上游参考 | 上游许可证 | 说明 |
|---|---|---|---|
| `src/unigal/engines/kirikiri/tlg.py` | [vn-tools/arc_unpacker](https://github.com/vn-tools/arc_unpacker) `dec/kirikiri/tlg/`（另参考 krkrz `LoadTLG.cpp`、Forlos/tlg.py、FreeMote）| GPL-3.0 | TLG5/6/0 解码算法为该 C++ 实现的 Python 移植 |
| `src/unigal/engines/g00/g00.py` | `vaconv` 的 G00 解码实现 | GPL | G00 type2 LZSS 解码与分块结构参考其实现 |
| `docs/KIF.md`（及其记述的结构/算法说明，含 `src/unigal/engines/kif/` 的派生实现） | GARbro `ArcFormats/CatSystem/ArcINT.cs` | GPL | KIF 归档结构与解密流程参考 GARbro 实现 |

> 说明：`docs/KIF.md` 明确注明上游 ArcINT.cs 为 GPL；其对应的 KIF 解析/文件名
> 还原逻辑属于该上游的衍生实现。其余仅「参考阅读、未复制代码」的开源项目
> （如 GARbro 的 MIT 部分、cxdec-hxv4-static-analysis、siglus-ssu、
> UsefulUnpack 的 MT19937 测试向量等）已在对应源码注释中标注出处，不受
> 本节约束，但请保留出处署名。

## 重写计划

为避免 GPL 传染范围影响希望以宽松许可证使用本项目的下游，计划在后续版本
重写上表中的衍生文件，使其**仅依据公开格式说明与自建回归样本**独立实现：

1. 保留现行回归测试（TLG/G00/KIF 的逐像素/逐字节一致性断言）作为行为契约；
2. 依据格式文档 + 实测样本重写实现，不复制上游代码结构；
3. 重写完成后删除本表对应条目，并在 `CHANGELOG.md` 注明。

在此之前，若你分发本项目（含源码或二进制），请将上表部分视为 GPL 系代码处理，
或联系维护者获取替代授权。

## 商标与素材

本项目与上述游戏公司/作品无任何关联；仓库内不包含任何游戏素材，
回归清单只保存文件校验值与几何元数据。
