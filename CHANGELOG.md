# 更新日志

## [Unreleased]

### 修复

- TLG6 解码按 arc_unpacker `tlg6_decoder.cc` / FreeMote `TlgImageConverter.cs` 重写：
  Golomb 载荷位移、avg/med 选择位、完整 BGRA 像素读取、B/G/R/A 通道顺序、
  位池尾部 4 字节哨兵、JIT 与纯 Python 路径的字典同步
- `load_key_file` 现在能识别 `.tjs` / `.txt`，直接从 `xp3filter.tjs` 提取 Cxdec 密钥块

### 新增

- TLG6 端到端回归测试（按参考位流逐位构造，不再是只测常量表）
- CLI / GUI 的 `--key-file` 支持 `xp3filter.tjs`
- CI 增加覆盖率采集，并安装 GUI 依赖、以 offscreen 模式运行全部用例

## [0.1.0] - 2026-12-01

- 初始 Alpha：YU-RIS / Kirikiri / Ren'Py 三引擎，CLI + GUI + Python 库三种入口
- XP3 / YPF / RPA / PSB / pimg / TLG0/5/6 解析，图层拆分与合成
- 路径安全清洗、JSON 报告、批量解包、内容预览、mmap 流式读取、numba 加速
