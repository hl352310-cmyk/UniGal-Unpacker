# 发布操作手册（v0.1.0）

本文件记录 0.1.0 的发布状态。

**PyPI 已发布**：https://pypi.org/project/unigal-unpacker/0.1.0/
已用隔离 venv 从 PyPI 安装验证：API / CLI / 真实解包端到端全部通过。

**GitHub**：提交与 `v0.1.0` tag 已成功推送（远程 tag 指向 `73d296d`）；
Release 由用户手动创建（2026-12-01）。未认证的 API 查询返回 404，
推测仓库为私有或代理限制，不影响 git 推送结果。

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

## GitHub 推送与 Release（✅ 已完成 2026-12-01）

```bash
cd D:/GitHub/UniGal-Unpacker
git push origin main
git push origin v0.1.0 --force    # 因 tag 重新对齐过，需强制更新
```

网络恢复后已完成推送：远程 tag `v0.1.0` 指向提交 `73d296d`，与本地一致。
Release 由用户手动在网页创建。

<details>
<summary>过程中的网络问题（已解决）</summary>

期间代理曾返回 502 导致 `github.com` 不可达，`git push` 卡住；
终止卡住的进程后，网络恢复即推送成功。
未认证 API 对仓库返回 404（根端点与用户页正常 200），
推测仓库为私有；这不影响已完成的 git 推送。

</details>

## 版本检查清单（执行前）

```bash
python -c "import unigal; print(unigal.__version__)"   # 应为 0.1.0
grep '^version' pyproject.toml                          # 应为 0.1.0
git tag -l                                              # 应有 v0.1.0
python -m twine check dist/*                            # 两个 PASSED
python -m pytest -q --cov=unigal --cov-fail-under=80    # 273 passed
```
