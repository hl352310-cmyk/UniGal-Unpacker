# 发布操作手册

本文件记录 0.1.0 / 0.1.1 / 0.2.0 / 0.3.0 / 0.4.0 / 0.5.0 / 0.5.1 / 0.6.0 / 0.7.0 / 0.7.1 / 1.0.0 / 1.0.1 的发布状态。

**PyPI 已发布**：
- https://pypi.org/project/unigal-unpacker/0.1.0/
- https://pypi.org/project/unigal-unpacker/0.1.1/
- https://pypi.org/project/unigal-unpacker/0.2.0/
- https://pypi.org/project/unigal-unpacker/0.3.0/
- https://pypi.org/project/unigal-unpacker/0.4.0/
- https://pypi.org/project/unigal-unpacker/0.5.0/
- https://pypi.org/project/unigal-unpacker/0.5.1/
- https://pypi.org/project/unigal-unpacker/0.6.0/
- https://pypi.org/project/unigal-unpacker/0.7.0/
- https://pypi.org/project/unigal-unpacker/0.7.1/
- https://pypi.org/project/unigal-unpacker/1.0.0/  ← 稳定版
- https://pypi.org/project/unigal-unpacker/1.0.1/

各版本均用隔离 venv 从 PyPI 安装验证：API / CLI / 真实解包端到端全部通过。
1.0.1 额外验证：12 引擎、417 测试、OWP 68 文件/279MB 解码。
1.0.0 额外验证：11 引擎、403 测试、OVK 153 条目 OggS。
0.7.0 额外验证：10 引擎、KIF config.int 8 条目（ADV.XML 明文）、
G00 type3（ffd8/ffd9）。
0.6.0 额外验证：G00 type3 输出 .jpeg（ffd8/ffd9）、LAC 归档 57 条目
OggS 载荷、9 个引擎注册。

**GitHub**：七个版本的提交与 tag 均已推送，Release 均已创建
（0.5.1 于 2026-12-02）：

| 版本 | tag | Release | 构建产物 |
|---|---|---|---|
| 1.0.1 | `v1.0.1` → `0b932b3` | ✅ | wheel + sdist |
| 1.0.0 | `v1.0.0` → `db6e2b6` | ✅ 稳定版 | wheel + sdist |
| 0.7.1 | `v0.7.1` → `95e81e7` | ✅ | wheel + sdist |
| 0.7.0 | `v0.7.0` → `b246cdc` | ✅ | wheel + sdist |
| 0.6.0 | `v0.6.0` → `3b8f60d` | ✅ | wheel + sdist |
| 0.5.1 | `v0.5.1` → `3b824a3` | ✅ | wheel + sdist |
| 0.5.0 | `v0.5.0` → `9c736ce` | ✅ | wheel + sdist |
| 0.4.0 | `v0.4.0` → `f476055` | ✅ | wheel + sdist |
| 0.3.0 | `v0.3.0` → `8db8c6b` | ✅ | wheel + sdist |
| 0.2.0 | `v0.2.0` → `c2f8c22` | ✅ 补建 | wheel + sdist |
| 0.1.1 | `v0.1.1` → `a064ab3` | ✅ 补建 | 无（对齐版本） |
| 0.1.0 | `v0.1.0` → `c51247e` | ✅ 用户手动创建 | wheel + sdist |

其中 `v0.1.1` 与 `v0.2.0` 的 Release 是后续补建的：tag 随 `git push --tags`
推送后不会自动生成 Release（两者是 GitHub 上的独立对象），需单独创建。
仓库为公开仓库；早前未认证 API 返回 404 是代理/路径拼写问题，加 token 后正常。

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
未认证 API 对仓库返回 404（根端点与用户页正常 200），当时推测为私有仓库；
实际仓库为公开，加 token 后 API 正常返回 200，不影响 git 推送。

</details>

## git transport 被拦时的应急推送（2026-12-01 实测）

当代理允许 `api.github.com` 但拦截 `github.com` 的 git CONNECT 隧道（502）时，
可用 GitHub git data API 逐个重建提交并更新 ref，保留提交历史：

1. `POST /git/blobs`（base64 内容）→ 得到 blob sha
2. `POST /git/trees`（`base_tree` = 当前树 + 变更 entries）→ tree sha
3. `POST /git/commits`（message / tree / parents / author）→ commit sha
4. `PATCH /git/refs/heads/main`（`sha` = 新 commit）→ fast-forward

注意：新提交的 SHA 与本地不同（签名/时间戳差异），但树内容与提交信息一致；
本地 `origin/main` 需手动 `git update-ref refs/remotes/origin/main <新SHA>` 对齐。

## 版本检查清单（执行前）

```bash
python -c "import unigal; print(unigal.__version__)"   # 应为 0.2.0
grep '^version' pyproject.toml                          # 应为 0.2.0
git tag -l                                              # 应有 v0.1.0 / v0.1.1 / v0.2.0
python -m twine check dist/*                            # 两个 PASSED
python -m pytest -q --cov=unigal --cov-fail-under=80    # 317 passed, 81.22%
```

## 补建 Release（如 tag 已推但 Release 缺失）

`git push --tags` 只推 tag，不会创建 Release。用 GitHub API 补建：

```bash
export GH_TOKEN=<fine-grained token, Contents: read and write>
curl -s -H "Authorization: Bearer $GH_TOKEN" \
  -H "Accept: application/vnd.github+json" \
  -X POST https://api.github.com/repos/hl352310-cmyk/UniGal-Unpacker/releases \
  -d '{"tag_name":"v0.2.0","name":"v0.2.0","body":"...","draft":false,"prerelease":false}'
# 上传产物：
curl -s -H "Authorization: Bearer $GH_TOKEN" \
  -H "Content-Type: application/octet-stream" \
  --data-binary @dist/unigal_unpacker-0.2.0-py3-none-any.whl \
  "https://uploads.github.com/repos/hl352310-cmyk/UniGal-Unpacker/releases/<id>/assets?name=unigal_unpacker-0.2.0-py3-none-any.whl"
```
