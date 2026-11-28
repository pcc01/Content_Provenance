"""
GitHub Integration API Tests — pull/push/export-pr, mirroring the
offline-stub convention tests/test_cms_integration.py already uses:
monkeypatch the factory function in place, exercising the endpoint's
request/response wiring and provenance bookkeeping without needing a real
GitHub repo.

Run with: PYTHONPATH=. pytest tests/test_github_integration.py -v
"""

import pytest

from app.core.config import settings
from app.core.database import get_db
from app.core.integrations.base import PullRequestResult, RepoFile
from app.models.schemas import DeploymentContext, TranslationProject


class _StubRepoIntegration:
    """Records every call so tests can assert on exactly what would have
    been sent to the real GitHub API."""

    provider = "github"

    def __init__(self, pull_content="Pulled source text from GitHub."):
        self.pulled = []
        self.pr_calls = []
        self._pull_content = pull_content
        self._pr_number = 100

    async def pull_file(self, *, repo, path, ref):
        self.pulled.append({"repo": repo, "path": path, "ref": ref})
        if self._pull_content is None:
            return None
        return RepoFile(path=path, ref=ref, content=self._pull_content, sha="abc123")

    async def open_pull_request(self, *, repo, base, branch, title, body, files):
        self.pr_calls.append({
            "repo": repo, "base": base, "branch": branch,
            "title": title, "body": body, "files": files,
        })
        self._pr_number += 1
        return PullRequestResult(
            number=self._pr_number,
            url=f"https://github.com/{repo}/pull/{self._pr_number}",
            branch=branch,
            created=True,
        )


async def _create_unit(client, source_text="GitHub push test content.", target_text=None):
    payload = {
        "source_text": source_text,
        "source_language": "en-US",
        "target_language": "fr-FR",
        "method": "ai",
        "context": "website",
    }
    r = await client.post("/api/v1/translations/", json=payload)
    unit_id = r.json()["translation_unit_id"]
    if target_text is not None:
        db = get_db()
        unit = await db.get_translation_unit(unit_id)
        unit.target_text = target_text
        await db.save_translation_unit(unit)
    return unit_id


# ── Push ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_github_push_opens_pr_and_writes_provenance(client, monkeypatch):
    stub = _StubRepoIntegration()
    monkeypatch.setattr("app.core.github_service.get_repo_integration", lambda provider=None: stub)

    unit_id = await _create_unit(client, target_text="Contenu traduit.")
    r = await client.post("/api/v1/integrations/github/push", json={
        "unit_id": unit_id, "repo": "my-team/my-site", "path": "content/fr/welcome.md",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["repo"] == "my-team/my-site"
    assert body["path"] == "content/fr/welcome.md"
    assert body["provenance_path"] == "content/fr/welcome.md.provenance.json"
    assert body["pull_request_number"] == 101
    assert body["pull_request_created"] is True
    assert body["deployment_id"]

    assert len(stub.pr_calls) == 1
    call = stub.pr_calls[0]
    assert call["repo"] == "my-team/my-site"
    assert call["base"] == "main"
    assert call["branch"] == f"content-provenance/{unit_id[:8]}"
    assert call["files"]["content/fr/welcome.md"] == "Contenu traduit."
    prov_payload = call["files"]["content/fr/welcome.md.provenance.json"]
    assert '"bundle_id"' in prov_payload

    deps_r = await client.get(f"/api/v1/provenance/{unit_id}/deployments")
    assert deps_r.status_code == 200
    deployments = deps_r.json()
    assert any(
        d["context"] == "github" and d["location"] == f"github:my-team/my-site:content/fr/welcome.md@{call['branch']}"
        for d in deployments
    )


@pytest.mark.asyncio
async def test_github_push_reuses_existing_pr(client, monkeypatch):
    stub = _StubRepoIntegration()
    monkeypatch.setattr("app.core.github_service.get_repo_integration", lambda provider=None: stub)

    unit_id = await _create_unit(client, target_text="Contenu v1.")
    r1 = await client.post("/api/v1/integrations/github/push", json={
        "unit_id": unit_id, "repo": "my-team/my-site", "path": "content/fr/welcome.md",
        "branch": "content-provenance/shared-branch",
    })
    assert r1.status_code == 200
    assert len(stub.pr_calls) == 1


@pytest.mark.asyncio
async def test_github_push_missing_unit_404(client, monkeypatch):
    monkeypatch.setattr("app.core.github_service.get_repo_integration", lambda provider=None: _StubRepoIntegration())
    r = await client.post("/api/v1/integrations/github/push", json={
        "unit_id": "does-not-exist", "repo": "my-team/my-site", "path": "content/fr/welcome.md",
    })
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_github_push_no_target_text_400(client, monkeypatch):
    monkeypatch.setattr("app.core.github_service.get_repo_integration", lambda provider=None: _StubRepoIntegration())
    unit_id = await _create_unit(client, target_text="")  # simulate no target_text yet
    r = await client.post("/api/v1/integrations/github/push", json={
        "unit_id": unit_id, "repo": "my-team/my-site", "path": "content/fr/welcome.md",
    })
    assert r.status_code == 400


# ── Pull ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_github_pull_returns_fetched_text(client, monkeypatch):
    stub = _StubRepoIntegration(pull_content="Source text fetched from GitHub.")
    monkeypatch.setattr("app.core.github_service.get_repo_integration", lambda provider=None: stub)

    r = await client.get("/api/v1/integrations/github/pull", params={
        "repo": "my-team/my-site", "path": "content/en/welcome.md", "ref": "main",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["source_text"] == "Source text fetched from GitHub."
    assert body["source_id"] == "github:my-team/my-site:content/en/welcome.md@main"
    assert body["sha"] == "abc123"
    assert stub.pulled == [{"repo": "my-team/my-site", "path": "content/en/welcome.md", "ref": "main"}]


@pytest.mark.asyncio
async def test_github_pull_not_found_404(client, monkeypatch):
    stub = _StubRepoIntegration(pull_content=None)
    monkeypatch.setattr("app.core.github_service.get_repo_integration", lambda provider=None: stub)

    r = await client.get("/api/v1/integrations/github/pull", params={
        "repo": "my-team/my-site", "path": "content/en/missing.md", "ref": "main",
    })
    assert r.status_code == 404


# ── Export PR (bulk) ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_github_export_pr_writes_project_bundle(client, monkeypatch):
    stub = _StubRepoIntegration()
    monkeypatch.setattr("app.core.github_service.get_repo_integration", lambda provider=None: stub)

    unit_id = await _create_unit(client, source_text="Export me.", target_text="Exportez-moi.")

    db = get_db()
    project = TranslationProject(
        name="Export Test Project", source_language="en-US", target_languages=["fr-FR"],
        context=DeploymentContext.WEBSITE, translation_units=[unit_id],
    )
    await db.save_project(project)

    r = await client.post("/api/v1/integrations/github/export-pr", json={
        "project_id": project.id, "repo": "my-team/my-site", "path": "translations/export.json",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["unit_count"] == 1
    assert body["format"] == "json"
    assert body["pull_request_created"] is True

    assert len(stub.pr_calls) == 1
    content = stub.pr_calls[0]["files"]["translations/export.json"]
    assert "Exportez-moi." in content


@pytest.mark.asyncio
async def test_github_export_pr_missing_project_404(client, monkeypatch):
    monkeypatch.setattr("app.core.github_service.get_repo_integration", lambda provider=None: _StubRepoIntegration())
    r = await client.post("/api/v1/integrations/github/export-pr", json={
        "project_id": "does-not-exist", "repo": "my-team/my-site", "path": "translations/export.json",
    })
    assert r.status_code == 404


# ── Configuration / provider errors ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_github_status_reports_unconfigured(client, monkeypatch):
    monkeypatch.setattr(settings, "github_token", "")
    r = await client.get("/api/v1/integrations/github/status")
    assert r.status_code == 200
    assert r.json()["configured"] is False


@pytest.mark.asyncio
async def test_github_push_unconfigured_400(client, monkeypatch):
    monkeypatch.setattr(settings, "github_token", "")
    unit_id = await _create_unit(client, target_text="Unconfigured GitHub test.")
    r = await client.post("/api/v1/integrations/github/push", json={
        "unit_id": unit_id, "repo": "my-team/my-site", "path": "content/fr/x.md",
    })
    assert r.status_code == 400
    assert "GITHUB_TOKEN" in r.json()["detail"]


@pytest.mark.asyncio
async def test_github_unknown_provider_400(client):
    r = await client.get("/api/v1/integrations/github/status", params={"provider": "bogus-vcs"})
    assert r.status_code == 400
