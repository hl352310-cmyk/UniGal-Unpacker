# 发布操作手册（v0.1.0）

本文件记录 0.1.0 的发布状态。

**PyPI 已发布**：https://pypi.org/project/unigal-unpacker/0.1.0/
已用隔离 venv 从 PyPI 安装验证：API / CLI / 真实解包端到端全部通过。

**仍待执行**：GitHub push 与 Release（代理 502 导致 github.com 不可达）。

## 已完成（本地）

| 步骤 | 状态 | 产物 |
|---|---|---|
| CHANGELOG 整理 | ✅ | `a041682` |
| 本地 tag | ✅ | `v0.1.0`（annotated，指向 `252cadd`，即当前 HEAD）|
| sdist / wheel 构建 | ✅ | `dist/unigal_unpacker-0.1.0.tar.gz`、`*.whl` |
| twine 校验 | ✅ | 两个产物均 PASSED |
| 测试 | ✅ | 273 passed，覆盖率 80.54% |
| 冻结 API / 示例 / 迁移指南 | ✅ | `docs/API-STABILITY.md`、`examples/` |

## PyPI 上传（✅ 已完成 2026-12-01）

```bash
TWINE_USERNAME=__token__ TWINE_PASSWORD=<token> python -m twine upload dist/*
```

上传结果：两个产物均成功，页面 `https://pypi.org/project/unigal-unpacker/0.1.0/`。

端到端验证（隔离 venv，从 PyPI 安装）：

```
unigal.__version__        = 0.1.0
default_registry().all()  = yu-ris, kirikiri, renpy, reallive
unigal.exe list-engines   = 4 个引擎全部列出
unigal unpack ev204_a.pimg -> 1 个 PNG，0 失败
```

注意：本机 pip 默认走代理，索引同步滞后导致首次安装失败；
用 `--index-url https://pypi.org/simple` 直连即可正常安装。这是代理缓存问题，
不影响包本身——PyPI API 查询返回 200 且元数据完整。

## 待执行（外部动作，需网络/凭据）

### 1. 推送提交与 tag

```bash
cd D:/GitHub/UniGal-Unpacker
git push origin main
git push origin v0.1.0
```

**2026-12-01 阻塞原因**：代理返回 502，`https://github.com` 不可达
（`curl` 测试 `CONNECT tunnel failed, response 502`）。
凭据 helper 为 `manager`，但非交互环境无法弹出登录窗。
恢复网络后重跑即可，本地状态已就绪（main 含全部发布提交 + `v0.1.0` tag 指向 HEAD）。
由于远程查询在此环境同样受阻，无法确认此前的 push 是否已经落地；
网络恢复后先跑 `git status -sb` 与 `git ls-remote --tags origin` 核对，再决定是否重推。

### 2. 创建 GitHub Release

无 `gh` CLI。可网页操作：

- 打开 `https://github.com/hl352310-cmyk/UniGal-Unpacker/releases/new`
- 选择 tag `v0.1.0`
- 标题填 `v0.1.0`
- 正文直接复制 `CHANGELOG.md` 的 `[0.1.0]` 段落
- 上传 `dist/` 下两个文件作为附件（可选）

## 版本检查清单（执行前）

```bash
python -c "import unigal; print(unigal.__version__)"   # 应为 0.1.0
grep '^version' pyproject.toml                          # 应为 0.1.0
git tag -l                                              # 应有 v0.1.0
python -m twine check dist/*                            # 两个 PASSED
python -m pytest -q --cov=unigal --cov-fail-under=80    # 273 passed
```
