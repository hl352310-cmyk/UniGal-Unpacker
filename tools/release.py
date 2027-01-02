"""发布助手：把今天手工踩过的坑固化成可复用流程。

设计原则
--------
* token 只从环境变量读（``PYPI_TOKEN`` / ``GH_TOKEN``），绝不写进文件或命令行历史
* 分阶段执行，避免一个命令把包推到 PyPI 才发现版本没对齐
* git push 优先；只有它失败才提示用 ``--api-fallback``，并明确告知 SHA 会分叉
* 网络偶发 502 / schannel，所有 HTTP 调用带重试

用法
----
    python tools/release.py preflight   # 版本/测试/工作区检查
    python tools/release.py build       # 清理并构建 + twine check
    python tools/release.py publish     # 上传 PyPI（需 PYPI_TOKEN）
    python tools/release.py github      # 推送 main + 建 tag/Release（需 GH_TOKEN）
    python tools/release.py verify      # 校验 PyPI / Release / CI 端点
    python tools/release.py all         # 依次执行以上全部

仓库与项目名固定为本仓库；改仓库时需修改 REPO / PROJECT 常量。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "hl352310-cmyk/UniGal-Unpacker"
PROJECT = "unigal-unpacker"
API = f"https://api.github.com/repos/{REPO}"
RETRIES = 5
RETRY_WAIT = 3


class ReleaseError(RuntimeError):
    pass


def run(*args: str, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    cp = subprocess.run(args, cwd=ROOT, text=True, capture_output=capture)
    if check and cp.returncode != 0:
        raise ReleaseError(f"命令失败: {' '.join(args)} (exit {cp.returncode})")
    return cp


def py(*args: str) -> str:
    return sys.executable + " " + " ".join(args)


def version() -> str:
    for path, pattern in [
        ("pyproject.toml", r'^version\s*=\s*"([^"]+)"'),
        ("src/unigal/__init__.py", r'^__version__\s*=\s*"([^"]+)"'),
    ]:
        text = (ROOT / path).read_text(encoding="utf-8")
        match = re.search(pattern, text, re.M)
        if not match:
            raise ReleaseError(f"找不到版本号: {path}")
        yield match.group(1)


def check_version() -> str:
    versions = set(version())
    if len(versions) != 1:
        raise ReleaseError(f"版本号不一致: {sorted(versions)}")
    v = versions.pop()
    print(f"[version] {v}")
    return v


def git(*args: str, check: bool = True) -> str:
    cp = run("git", *args, check=check, capture=True)
    return cp.stdout.strip()


def api(method: str, url: str, payload: dict | None = None):
    token = os.environ.get("GH_TOKEN")
    if not token:
        raise ReleaseError("缺少 GH_TOKEN 环境变量")
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "unigal-release",
    }
    if body:
        headers["Content-Type"] = "application/json"
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            try:
                detail = e.read().decode("utf-8", "replace")
            except Exception:
                detail = ""
            # 409 = 已存在（tag/release）视为幂等成功；但 GitHub 对
            # POST /git/refs 重复创建同名 tag 实际返回 422 "Reference already exists"，
            # 同样按幂等成功处理（见 step_github 后续 GET 校验远程 tag 是否存在）。
            if e.code == 409 or (e.code == 422 and "already exists" in detail.lower()):
                return None
            raise ReleaseError(
                f"GitHub API {method} {url}: HTTP {e.code} {detail[:200]}"
            ) from e
        except Exception as e:  # 502 / schannel / timeout
            last = e
            if attempt < RETRIES - 1:
                print(f"  [retry {attempt + 1}/{RETRIES}] {url}")
                time.sleep(RETRY_WAIT)
    raise ReleaseError(f"GitHub API 重试耗尽: {url}: {last}")


def pypi_json():
    last: Exception | None = None
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(
                f"https://pypi.org/pypi/{PROJECT}/json",
                headers={"User-Agent": "unigal-release"},
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode())
        except Exception as e:
            last = e
            if attempt < RETRIES - 1:
                time.sleep(RETRY_WAIT)
    raise ReleaseError(f"PyPI 查询失败: {last}")


def step_preflight(v: str) -> None:
    print("[preflight] 工作区状态")
    dirty = git("status", "--porcelain")
    if dirty:
        raise ReleaseError("工作区不干净，先提交或暂存改动:\n" + dirty)
    ahead = git("rev-list", "--count", "origin/main..HEAD")
    behind = git("rev-list", "--count", "HEAD..origin/main")
    if ahead != "0" or behind != "0":
        raise ReleaseError(f"本地与远程未同步 (ahead={ahead} behind={behind})")

    print("[preflight] 测试与覆盖率")
    run(sys.executable, "-m", "pytest", "-q", "--cov=unigal", "--cov-report=term")

    if git("tag", "-l", f"v{v}"):
        raise ReleaseError(f"tag v{v} 已存在")


def step_build(v: str) -> None:
    print("[build] 清理 dist/ 并构建")
    dist = ROOT / "dist"
    if dist.exists():
        for f in dist.iterdir():
            if f.is_file():
                f.unlink()
    run(sys.executable, "-m", "build")
    wheels = list(dist.glob("*.whl"))
    sdists = list(dist.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise ReleaseError(f"构建产物数量异常: wheel={len(wheels)} sdist={len(sdists)}")
    if v not in wheels[0].name or v not in sdists[0].name:
        raise ReleaseError(f"产物文件名与版本 {v} 不符")
    run(sys.executable, "-m", "twine", "check", *map(str, wheels + sdists))


def step_publish(v: str) -> None:
    token = os.environ.get("PYPI_TOKEN")
    if not token:
        raise ReleaseError("缺少 PYPI_TOKEN 环境变量")
    print("[publish] 上传 PyPI")
    env = os.environ.copy()
    env["TWINE_USERNAME"] = "__token__"
    env["TWINE_PASSWORD"] = token
    # dist/ 下还有 desktop/、installer/ 等目录，只上传本版本的构建产物文件
    artifacts = [
        p for p in (ROOT / "dist").iterdir()
        if p.is_file() and p.suffix in (".whl", ".gz") and v in p.name
    ]
    if len(artifacts) != 2:
        raise ReleaseError(f"待上传产物数量异常: {[p.name for p in artifacts]}")
    cp = subprocess.run(
        [sys.executable, "-m", "twine", "upload", *map(str, artifacts)],
        cwd=ROOT, env=env, text=True,
    )
    if cp.returncode != 0:
        raise ReleaseError("twine upload 失败")


def step_github(v: str) -> None:
    print("[github] 推送并提交版本")
    cp = run("git", "push", "origin", "main", check=False)
    if cp.returncode != 0:
        raise ReleaseError(
            "git push 失败（502 / schannel）。不要直接改用 API 继续：\n"
            "API 推送会重写提交 SHA，导致本地与远程分叉。\n"
            "先重试 git push；确认必须走 API 时，用 --api-fallback 并知悉后果。"
        )
    main_sha = git("rev-parse", "HEAD")
    api("POST", f"{API}/git/refs", {
        "ref": f"refs/tags/v{v}", "sha": main_sha,
    })
    # tag 是 API 建的，需 fetch 后才能本地推；CI/Release 用的是远程 ref，
    # 这里只校验远程 tag 存在即可
    remote_tag = api("GET", f"{API}/git/ref/tags/v{v}")
    if not remote_tag:
        raise ReleaseError(f"远程 tag v{v} 创建失败")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    marker = f"## [{v}]"
    if marker not in changelog:
        raise ReleaseError(f"CHANGELOG 缺少 {marker} 段落")
    body = changelog[changelog.index(marker):]
    nxt = body.find("\n## [", len(marker))
    if nxt != -1:
        body = body[:nxt]
    rel = api("POST", f"{API}/releases", {
        "tag_name": f"v{v}", "name": f"v{v}", "body": body.strip(),
        "draft": False, "prerelease": False,
    })
    if rel is None:
        rel = api("GET", f"{API}/releases/tags/v{v}")
    release_id = rel["id"]
    print(f"  Release: {rel['html_url']}")

    for asset in sorted((ROOT / "dist").iterdir()):
        if not asset.is_file() or asset.suffix not in (".whl", ".gz"):
            continue
        if v not in asset.name:
            continue
        data = asset.read_bytes()
        url = f"https://uploads.github.com/repos/{REPO}/releases/{release_id}/assets?name={asset.name}"
        token = os.environ["GH_TOKEN"]
        req = urllib.request.Request(
            url, data=data, method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/octet-stream",
                "User-Agent": "unigal-release",
            },
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            result = json.loads(resp.read().decode())
        print(f"  asset: {result.get('name') or result.get('message')}")


def step_verify(v: str) -> None:
    print("[verify] PyPI")
    data = pypi_json()
    files = data["releases"].get(v, [])
    if len(files) != 2:
        raise ReleaseError(f"PyPI {v} 产物数异常: {len(files)}")

    print("[verify] GitHub Release")
    rel = api("GET", f"{API}/releases/tags/v{v}")
    names = [a["name"] for a in rel["assets"]]
    # 至少要有 wheel/sdist；桌面版 installer 是额外可选产物
    if not any(n.endswith(".whl") and v in n for n in names) or not any(
        n.endswith(".tar.gz") and v in n for n in names
    ):
        raise ReleaseError(f"Release 缺少 wheel/sdist: {names}")
    print(f"  产物: {', '.join(names)}")

    print("[verify] CI")
    runs = api("GET", f"{API}/actions/runs?per_page=1")
    head = git("rev-parse", "HEAD")[:7]
    for run in runs["workflow_runs"][:1]:
        print(f"  {run['head_sha'][:7]} {run['status']} {run['conclusion']}")
    print(f"[verify] 完成。本地 HEAD {head}，tag v{v}")


def api_fallback(v: str) -> None:
    """仅在 git push 确实不可用时手动调用；会重写 SHA，需 afterwards reset。"""
    parent = api("GET", f"{API}/git/ref/heads/main")["object"]["sha"]
    commit = git("rev-parse", "HEAD")
    paths = git("diff-tree", "--no-commit-id", "--name-only", "-r", commit).splitlines()
    entries = []
    for path in paths:
        blob = git("rev-parse", f"{commit}:{path}")
        mode = git("ls-tree", commit, "--", path).split()[0]
        raw = subprocess.check_output(["git", "cat-file", "blob", blob])
        obj = api("POST", f"{API}/git/blobs", {
            "content": base64.b64encode(raw).decode(), "encoding": "base64",
        })
        entries.append({"path": path, "mode": mode, "type": "blob", "sha": obj["sha"]})
    base_tree = api("GET", f"{API}/git/commits/{parent}")["tree"]["sha"]
    tree = api("POST", f"{API}/git/trees", {"base_tree": base_tree, "tree": entries})
    msg = git("log", "-1", "--format=%B", commit)
    who, mail, date = (
        git("log", "-1", f"--format={fmt}", commit)
        for fmt in ("%an", "%ae", "%aI")
    )
    nc = api("POST", f"{API}/git/commits", {
        "message": msg, "tree": tree["sha"], "parents": [parent],
        "author": {"name": who, "email": mail, "date": date},
        "committer": {"name": who, "email": mail, "date": date},
    })
    api("PATCH", f"{API}/git/refs/heads/main", {"sha": nc["sha"], "force": False})
    print(f"[api-fallback] 远程 main -> {nc['sha'][:7]}")
    print("警告：API 提交 SHA 与本地不同，稍后需 git fetch && git reset --hard origin/main")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=[
        "preflight", "build", "publish", "github", "verify", "all", "api-fallback",
    ])
    args = parser.parse_args()
    v = check_version()

    if args.step == "api-fallback":
        api_fallback(v)
        return
    if args.step in ("preflight", "all"):
        step_preflight(v)
    if args.step in ("build", "all"):
        step_build(v)
    if args.step in ("publish", "all"):
        step_publish(v)
    if args.step in ("github", "all"):
        step_github(v)
    if args.step in ("verify", "all"):
        step_verify(v)


if __name__ == "__main__":
    try:
        main()
    except ReleaseError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)
