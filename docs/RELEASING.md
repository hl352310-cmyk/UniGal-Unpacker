# 发布操作手册（v0.1.0）

本文件记录 0.1.0 的发布准备状态与待执行的外部动作。
2026-12-01 已完成所有本地准备；外部动作因网络/凭据阻塞，留待手动执行。

## 已完成（本地）

| 步骤 | 状态 | 产物 |
|---|---|---|
| CHANGELOG 整理 | ✅ | `a041682` |
| 本地 tag | ✅ | `v0.1.0`（annotated，指向 `252cadd`，即当前 HEAD）|
| sdist / wheel 构建 | ✅ | `dist/unigal_unpacker-0.1.0.tar.gz`、`*.whl` |
| twine 校验 | ✅ | 两个产物均 PASSED |
| 测试 | ✅ | 273 passed，覆盖率 80.54% |
| 冻结 API / 示例 / 迁移指南 | ✅ | `docs/API-STABILITY.md`、`examples/` |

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

### 3. 上传 PyPI

PyPI 网络可达（`curl https://pypi.org` 返回 200），但需要 API token：

```bash
# 用环境变量传 token，不落盘
TWINE_USERNAME=__token__ TWINE_PASSWORD=<你的 PyPI token> \
  python -m twine upload dist/*
```

测试环境可先传 TestPyPI：

```bash
TWINE_USERNAME=__token__ TWINE_PASSWORD=<TestPyPI token> \
  python -m twine upload --repository testpypi dist/*
```

**注意**：`0.1.0` 是首次发布。若 PyPI 上已有同名包且属于他人，
需要先确认命名空间归属，不要贸然上传。

## 版本检查清单（执行前）

```bash
python -c "import unigal; print(unigal.__version__)"   # 应为 0.1.0
grep '^version' pyproject.toml                          # 应为 0.1.0
git tag -l                                              # 应有 v0.1.0
python -m twine check dist/*                            # 两个 PASSED
python -m pytest -q --cov=unigal --cov-fail-under=80    # 273 passed
```
