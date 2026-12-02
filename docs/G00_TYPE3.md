# G00 type3（Siglus JPEG-xor）解密

## 结论：已支持（388/388）

G00 type3 **不是强加密**，本质是**固定 256 字节 XOR 表对 JPEG 流的循环异或**。

- 5 字节 G00 头（type=3 + width/height）之后是 XOR 混淆的 JPEG
- 解密：对 payload 逐字节 `^ G00_XOR_T[i & 0xFF]`
- 输出标准 JPEG（`FF D8 ... FF D9`）

实测 SPRB 388 个 type3 文件全部解出有效 JPEG，熵从 7.998 降到
平均 7.852（正常 JPEG 水平）。

## 早期误判（保留供参考）

最初观察到数据熵 7.998 bits/byte，且同分辨率文件前 628 字节完全相同，
误判为"高熵强加密、无已知明文不可行"。实际上：
- JPEG 本身熵就接近 8，XOR 固定表不改变熵
- 前 628 字节相同是因为这些背景图的 JPEG 前缀相同

教训：高熵不等于强加密，先检查 XOR/简单变换再下结论。

## 工具链线索

- `siglus-ssu`（pip 包，MIT）：`siglus-ssu -g --x <file|dir> <out>`
  实测 7897 个 g00 全部成功（含 type0/1/2/3）
- 备用：`N0zoM1z0/siglusengine-reverse-engineering` 的 `siglus_unpack.py`

本项目已**内嵌**其 `G00_XOR_T`（256 字节表，见
`src/unigal/engines/g00/g00.py`），无需外部依赖即可解密。

## 使用

```bash
unigal unpack b_bg999a_03.g00 -o out_dir
# 输出 sprite.jpeg（type3 自动用 .jpeg 扩展名）
```

Python API：`from unigal.engines.g00 import g00; g00.decode_g00(data)`。

## 已排除的假设

- 标准 LZSS 解码：从各偏移尝试均在首个 backref 越界（因为数据不是 LZSS）
- Kirikiri `xp3filter.tjs`：属于 Kirikiri 引擎，与 Siglus 的 g00 无关
