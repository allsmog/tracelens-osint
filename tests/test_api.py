from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tracelens.api import create_app
from tracelens.config import Settings
from tracelens.models import MatchStatus, SourceResult, UsernameScan


def _stub_scan():
    async def _scan(username: str, **kwargs) -> UsernameScan:
        return UsernameScan(
            username=username,
            results=[
                SourceResult(
                    source_id="github",
                    source_name="GitHub",
                    profile_url=f"https://github.com/{username}",
                    status=MatchStatus.found,
                    confidence=0.9,
                )
            ],
        )

    return _scan


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setattr("tracelens.api.app.scan_username", _stub_scan())
    settings = Settings(
        data_dir=tmp_path / "data",
        api_keys=(),
        api_rate_limit_per_minute=0,
        cache_enabled=False,
    )
    return TestClient(create_app(settings))


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_list_sources(client: TestClient) -> None:
    r = client.get("/v1/sources")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] >= 30
    assert any(s["id"] == "github" for s in body["sources"])


def test_scan_endpoint_persists_and_audits(client: TestClient) -> None:
    r = client.post("/v1/scan", json={"username": "alice"})
    assert r.status_code == 200
    scan = r.json()
    assert scan["username"] == "alice"
    scan_id = scan["scan_id"]
    # retrievable afterwards
    r2 = client.get(f"/v1/scans/{scan_id}")
    assert r2.status_code == 200
    # audit recorded
    r3 = client.get("/v1/audit")
    assert any(e["action"] == "scan" for e in r3.json())


def test_scan_missing_returns_404(client: TestClient) -> None:
    assert client.get("/v1/scans/nope").status_code == 404


def test_case_lifecycle(client: TestClient) -> None:
    created = client.post("/v1/cases", json={"name": "Op X", "tags": ["fraud"]})
    assert created.status_code == 201
    case_id = created.json()["id"]

    assert client.get(f"/v1/cases/{case_id}").status_code == 200
    assert len(client.get("/v1/cases").json()) == 1

    patched = client.patch(f"/v1/cases/{case_id}", json={"status": "closed"})
    assert patched.json()["status"] == "closed"

    scan = client.post(f"/v1/cases/{case_id}/scan", json={"username": "bob"})
    assert scan.status_code == 200
    scans = client.get(f"/v1/cases/{case_id}/scans")
    assert len(scans.json()) == 1

    assert client.delete(f"/v1/cases/{case_id}").status_code == 204
    assert client.get(f"/v1/cases/{case_id}").status_code == 404


def test_schedule_lifecycle(client: TestClient) -> None:
    created = client.post(
        "/v1/schedules", json={"username": "alice", "interval_seconds": 60}
    )
    assert created.status_code == 201
    sid = created.json()["id"]
    assert len(client.get("/v1/schedules").json()) == 1
    assert client.delete(f"/v1/schedules/{sid}").status_code == 204


def test_auth_required_when_keys_configured(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("tracelens.api.app.scan_username", _stub_scan())
    settings = Settings(
        data_dir=tmp_path / "data",
        api_keys=("s3cret",),
        api_rate_limit_per_minute=0,
    )
    c = TestClient(create_app(settings))
    assert c.get("/v1/sources").status_code == 401
    assert c.get("/v1/sources", headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.get("/v1/sources", headers={"X-API-Key": "s3cret"}).status_code == 200
    # bearer form also works
    assert c.get("/v1/sources", headers={"Authorization": "Bearer s3cret"}).status_code == 200


def test_rate_limit(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("tracelens.api.app.scan_username", _stub_scan())
    settings = Settings(
        data_dir=tmp_path / "data",
        api_keys=(),
        api_rate_limit_per_minute=2,
    )
    c = TestClient(create_app(settings))
    assert c.get("/health").status_code == 200  # /health has no auth dependency
    assert c.get("/v1/sources").status_code == 200
    assert c.get("/v1/sources").status_code == 200
    assert c.get("/v1/sources").status_code == 429


def test_audit_limit_is_bounded(client: TestClient) -> None:
    assert client.get("/v1/audit?limit=999999").status_code == 422
    assert client.get("/v1/audit?limit=50").status_code == 200


def test_rate_limiter_unit(monkeypatch) -> None:
    from tracelens.api import auth

    clock = {"t": 1000.0}
    monkeypatch.setattr(auth.time, "time", lambda: clock["t"])
    limiter = auth.RateLimiter(per_minute=2)
    assert limiter.check("a") and limiter.check("a")
    assert not limiter.check("a")  # over budget
    assert limiter.check("b")  # independent bucket
    # advancing past the window clears counts (no unbounded growth)
    clock["t"] += 61
    assert limiter.check("a")
    assert len(limiter._counts) == 1
