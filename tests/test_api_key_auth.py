"""
API key enforcement tests (app/core/security.py) — exercises
settings.api_key_required gating /api/ routes behind X-API-Key, previously
an unenforced settings pair (see ROADMAP.md's Multi-Tenancy & Auth section).

Run with: PYTHONPATH=. pytest tests/test_api_key_auth.py -v
"""

import pytest

from app.core.config import settings


@pytest.mark.asyncio
async def test_api_disabled_by_default_requests_pass(client):
    # API_KEY_REQUIRED=false is the documented default — no header needed.
    r = await client.get("/health")
    assert r.status_code == 200
    r = await client.get("/api/v1/translations/")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_enforced_rejects_missing_key(client, monkeypatch):
    monkeypatch.setattr(settings, "api_key_required", True)
    monkeypatch.setattr(settings, "api_key", "s3cret")
    r = await client.get("/api/v1/translations/")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_enforced_rejects_wrong_key(client, monkeypatch):
    monkeypatch.setattr(settings, "api_key_required", True)
    monkeypatch.setattr(settings, "api_key", "s3cret")
    r = await client.get("/api/v1/translations/", headers={"X-API-Key": "wrong"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_enforced_accepts_correct_key(client, monkeypatch):
    monkeypatch.setattr(settings, "api_key_required", True)
    monkeypatch.setattr(settings, "api_key", "s3cret")
    r = await client.get("/api/v1/translations/", headers={"X-API-Key": "s3cret"})
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_enforced_still_allows_non_api_routes(client, monkeypatch):
    # /health, /docs, the SPA, etc. aren't the surface this protects.
    monkeypatch.setattr(settings, "api_key_required", True)
    monkeypatch.setattr(settings, "api_key", "s3cret")
    r = await client.get("/health")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_enforced_still_allows_tms_webhook_path_without_api_key(client, monkeypatch):
    # The TMS webhook authenticates via its own ?secret=, not X-API-Key —
    # it's GitHub/Crowdin calling us, not our own caller. Expect it to reach
    # app/api/tms.py's own auth check (401 for a bad/missing secret) rather
    # than being rejected by the API-key middleware first.
    monkeypatch.setattr(settings, "api_key_required", True)
    monkeypatch.setattr(settings, "api_key", "s3cret")
    monkeypatch.setattr(settings, "crowdin_webhook_secret", "webhook-secret")
    r = await client.post("/api/v1/integrations/tms/webhook", content=b"{}")
    assert r.status_code == 401
    assert "webhook secret" in r.json()["detail"]
