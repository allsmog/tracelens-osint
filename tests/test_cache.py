from __future__ import annotations

from tracelens.cache import ResultCache
from tracelens.models import MatchStatus, SourceResult


def _result(sid: str = "github") -> SourceResult:
    return SourceResult(
        source_id=sid,
        source_name="GitHub",
        profile_url="https://github.com/x",
        status=MatchStatus.found,
        confidence=0.9,
    )


def test_set_get_roundtrip(tmp_path) -> None:
    cache = ResultCache(tmp_path, ttl_seconds=1000)
    assert cache.get("github", "x") is None
    cache.set("github", "x", _result())
    got = cache.get("github", "x")
    assert got is not None
    assert got.confidence == 0.9
    assert got.from_cache is True


def test_disabled_cache_is_noop(tmp_path) -> None:
    cache = ResultCache(tmp_path, enabled=False)
    cache.set("github", "x", _result())
    assert cache.get("github", "x") is None


def test_ttl_expiry(tmp_path, monkeypatch) -> None:
    import tracelens.cache as cache_mod

    clock = {"t": 1000.0}
    monkeypatch.setattr(cache_mod.time, "time", lambda: clock["t"])
    cache = ResultCache(tmp_path, ttl_seconds=10)
    cache.set("github", "x", _result())
    assert cache.get("github", "x") is not None
    clock["t"] += 20  # past TTL
    assert cache.get("github", "x") is None


def test_clear_and_purge(tmp_path, monkeypatch) -> None:
    import tracelens.cache as cache_mod

    clock = {"t": 1000.0}
    monkeypatch.setattr(cache_mod.time, "time", lambda: clock["t"])
    cache = ResultCache(tmp_path, ttl_seconds=10)
    cache.set("a", "x", _result("a"))
    cache.set("b", "x", _result("b"))
    clock["t"] += 20
    cache.set("c", "x", _result("c"))  # fresh
    assert cache.purge_expired() == 2
    assert cache.clear() == 1


def test_username_is_case_sensitive_in_key(tmp_path) -> None:
    # Many sources are case-sensitive; a cached "Alice" must not satisfy "alice".
    cache = ResultCache(tmp_path, ttl_seconds=1000)
    cache.set("github", "Alice", _result())
    assert cache.get("github", "alice") is None
    assert cache.get("github", "Alice") is not None
