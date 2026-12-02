"""`.owp` 混淆音频测试（全部合成，无样本依赖）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from unigal import OwpAdapter, default_registry
from unigal.engines.owp import owp


def _build_owp(ogg: bytes) -> bytes:
    return bytes(b ^ owp.XOR_KEY for b in ogg)


class TestOwp:
    def test_is_and_decode(self):
        ogg = b"OggS" + b"\x00" * 28
        blob = _build_owp(ogg)
        assert owp.is_owp(blob)
        assert owp.decode(blob) == ogg

    def test_rejects_plain_ogg(self):
        assert not owp.is_owp(b"OggS" + b"\0" * 12)
        with pytest.raises(owp.OwpError):
            owp.decode(b"OggS" + b"\0" * 12)

    def test_decode_rejects_short(self):
        assert not owp.is_owp(b"xxx")


class TestOwpAdapter:
    def test_registered(self):
        assert "owp" in {a.engine_id for a in default_registry().all()}

    def test_list_and_unpack(self, tmp_path):
        ogg = b"OggS" + b"\x02\x00\x00\x00" + b"\0" * 20
        p = tmp_path / "bgm01.owp"
        p.write_bytes(_build_owp(ogg))
        ad = OwpAdapter()
        assert ad.can_handle(p)
        entries = ad.list_entries(p)
        assert [e.name for e in entries] == ["bgm01.ogg"]
        result = ad.unpack(p, tmp_path / "out")
        assert result.failed == 0
        assert len(result.items) == 1
        assert result.items[0].path.read_bytes() == ogg

    def test_can_handle_rejects_other(self, tmp_path):
        p = tmp_path / "x.owp"
        p.write_bytes(b"NOPE" + b"\0" * 20)
        assert not OwpAdapter().can_handle(p)

    def test_unpack_filter(self, tmp_path):
        from unigal.core.filters import FilterSpec

        p = tmp_path / "a.owp"
        p.write_bytes(_build_owp(b"OggS" + b"\0" * 12))
        r = OwpAdapter().unpack(p, tmp_path / "out", filters=FilterSpec(include=["nothing*"]))
        assert r.skipped == 1
        assert not r.items
