# 更新日志

## [Unreleased]

### 新增

- 发布工程：冻结公共 API（`docs/API-STABILITY.md`）、两个可运行示例
  （`examples/batch_unpack.py` / `inspect_before_unpack.py`）、API 守门测试；
  SPDX license 元数据、完整 Python 版本 classifiers；sdist/wheel 构建验证通过
- 真实样本回归集：50 个 pimg 图层几何快照 + 23 个封包的 hash/索引回放，
  **只存校验值不含版权素材**；异常层结构测试确认退回散图而非静默拼错
  （`tools/gen_layer_snapshot.py` / `tools/gen_sample_manifest.py`）

### 验收

- TLG6 真实样本验收：重跑 `缘之空/patch.xp3`，101 个此前失败的 TLG6 全部转为 PNG，
  0 警告；101/101 尺寸匹配，抽样肉眼确认图像正常。状态从「待验证」升为「可用」

### 修复

- TLG6 解码按 arc_unpacker `tlg6_decoder.cc` / FreeMote `TlgImageConverter.cs` 重写：
  Golomb 载荷位移、avg/med 选择位、完整 BGRA 像素读取、B/G/R/A 通道顺序、
  位池尾部 4 字节哨兵、JIT 与纯 Python 路径的字典同步
- `load_key_file` 现在能识别 `.tjs` / `.txt`，直接从 `xp3filter.tjs` 提取 Cxdec 密钥块

### 新增

- TLG6 端到端回归测试（按参考位流逐位构造，不再是只测常量表）
- CLI / GUI 的 `--key-file` 支持 `xp3filter.tjs`
- CI 增加覆盖率采集，并安装 GUI 依赖、以 offscreen 模式运行全部用例
- CI 覆盖率门槛 80%（实测基线 81%，有/无 numba 两条路径均验证）；
  matrix 增加 macOS，GUI 用例三平台 offscreen 运行

## [0.1.0] - 2026-12-01

- 初始 Alpha：YU-RIS / Kirikiri / Ren'Py 三引擎，CLI + GUI + Python 库三种入口
- XP3 / YPF / RPA / PSB / pimg / TLG0/5/6 解析，图层拆分与合成
- 路径安全清洗、JSON 报告、批量解包、内容预览、mmap 流式读取、numba 加速
