# PSB 多版本测试样本（CC0）

本目录的二进制样本来自 [FreeMote.Samples](https://github.com/Dual-Vector-Foil/FreeMote.Samples)
（提交 `5c23b060795a5b5d5fd90d47dc538bd2ecd9bc38`），原仓库以 **CC0 1.0**
（公有领域贡献）发布，可自由再分发用于测试与研究。这里只挑选了小体积、
覆盖各版本与壳类型的文件，完整清单与校验和见 `MANIFEST.json`。

| 文件 | 版本/形式 | 用途 |
|---|---|---|
| `v1_demo.scn` | PSB v1 | v1 键名偏移表 + v1 对象布局 |
| `v2_sound_at9.psb` | PSB v2 | v2 头（40B）、资源块、字符串索引 |
| `v2_sound_xwma.psb` | PSB v2 | v2 对象/List、嵌套资源 |
| `v3_array_root.psb` | PSB v3 | 根节点为数组（非对象） |
| `v3_sound_nxopus.psb` | PSB v3 | v3 常规对象 + 资源块 |
| `v3_pimg_config_message.pimg` | PSB v3 / pimg | 图层键名、ResourceReuse（74 块） |
| `mdf_v4_e00.psb` | MDF 壳 → PSB v4 | 明文 zlib 壳、v4 头（56B）与额外块表 |
| `mdf_enc_config_info.psb` | MDF 壳 + MT19937 | 无密钥应报错（错误路径） |
| `mdf_enc_fileinfo.psb` | MDF 壳 + MT19937 | 无密钥应报错（错误路径） |
| `mfl_e_viewer.psb` | MFL（FastLZ）壳 | 暂不支持，应报"不是 PSB" |
| `mxb_scenario_info.psb` | MXB 壳 | 暂不支持，应报"不是 PSB" |

格式说明见 `docs/PSB_FORMATS.md`；测试见 `tests/test_psb_multiversion.py`。
