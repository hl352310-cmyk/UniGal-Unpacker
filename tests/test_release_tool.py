"""tools/release.py 的 API 幂等语义护栏。

GitHub 对重复创建同名 tag 的 ``POST /git/refs`` 返回 **422
``Reference already exists``**（不是文档常写的 409）。发布流程允许
「先手工打 tag、再补 Release」的路径，因此 ``api()`` 必须把这类 422
按幂等成功处理，同时不能把无关 422 也吞掉。
"""

import importlib.util
import io
import urllib.error
from pathlib import Path

import pytest

_RELEASE_PY = Path(__file__).resolve().parents[1] / "tools" / "release.py"


def _load_release_module():
    spec = importlib.util.spec_from_file_location("unigal_release_tool", _RELEASE_PY)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


release = _load_release_module()

_URL = "https://api.github.com/repos/example/repo/git/refs"


def _http_error(code: int, body: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        _URL, code, f"HTTP {code}", hdrs=None, fp=io.BytesIO(body.encode("utf-8"))
    )


def _patch_urlopen(monkeypatch, exc: Exception) -> None:
    def _raise(*args, **kwargs):
        raise exc

    monkeypatch.setattr(release.urllib.request, "urlopen", _raise)


@pytest.fixture(autouse=True)
def _gh_token(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "test-token")


class TestApiIdempotency:
    def test_existing_tag_422_is_idempotent_success(self, monkeypatch):
        body = '{"message":"Reference already exists","status":"422"}'
        _patch_urlopen(monkeypatch, _http_error(422, body))

        assert release.api("POST", _URL, {"ref": "refs/tags/v9.9.9", "sha": "abc"}) is None

    def test_409_is_idempotent_success(self, monkeypatch):
        _patch_urlopen(monkeypatch, _http_error(409, '{"message":"Validation Failed"}'))

        assert release.api("POST", _URL, {"tag_name": "v9.9.9"}) is None

    def test_422_without_already_exists_raises(self, monkeypatch):
        body = '{"message":"Validation Failed: sha is invalid"}'
        _patch_urlopen(monkeypatch, _http_error(422, body))

        with pytest.raises(release.ReleaseError) as excinfo:
            release.api("POST", _URL, {"ref": "refs/tags/v9.9.9", "sha": "abc"})
        assert "422" in str(excinfo.value)

    def test_other_http_error_raises_with_body_hint(self, monkeypatch):
        _patch_urlopen(monkeypatch, _http_error(404, '{"message":"Not Found"}'))

        with pytest.raises(release.ReleaseError) as excinfo:
            release.api("GET", _URL)
        assert "404" in str(excinfo.value)
        assert "Not Found" in str(excinfo.value)

    def test_success_returns_parsed_json(self, monkeypatch):
        class _Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"id": 42}'

        monkeypatch.setattr(
            release.urllib.request, "urlopen", lambda *a, **k: _Response()
        )
        assert release.api("GET", _URL) == {"id": 42}

    def test_missing_token_raises(self, monkeypatch):
        monkeypatch.delenv("GH_TOKEN", raising=False)
        with pytest.raises(release.ReleaseError):
            release.api("GET", _URL)
