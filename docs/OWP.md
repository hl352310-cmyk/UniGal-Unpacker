# `.owp` 混淆音频

## 结论：已支持（第 12 个引擎 `owp`）

`.owp` 不是归档，而是**整文件 XOR 0x39 的 OGG Vorbis**。
魔数 `v^^j` 异或 0x39 即 `OggS`。68 个真实样本 / 279MB 全部还原为
合法 OGG（每个至少 2 个 OggS 页）。

## 解码

```
output[i] = input[i] ^ 0x39
```

适配器把单文件当作「1 条目的归档」处理，输出 `{原名}.ogg`。

## 使用

```bash
unigal unpack bgm01.owp -o out_dir
# 得到 bgm01.ogg
```

Python API：`OwpAdapter` / `unigal.engines.owp.owp.decode()`。
