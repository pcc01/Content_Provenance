"""GitHub Integration API — ROADMAP.md's "push content in and extract
content to GitHub or a dev team's own tools."

POST /api/v1/integrations/github/push        push one unit's translation +
                                              full provenance into a PR
POST /api/v1/integrations/github/export-pr   export a whole project (JSON
                                              or XLIFF bundle) into a PR
GET  /api/v1/integrations/github/pull        read a file's current content
                                              (to seed a translation)
GET  /api/v1/integrations/github/status      is the given provider configured?

GitHub is the only working provider today; the request/response shape
follows the same pattern as the CMS (app/api/integrations.py) and TMS
(app/api/tms.py) integrations. Every write goes through a pull request —
see app/core/integrations/base.py's RepoIntegration docstring for why.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.core.config import settings
from app.core.github_service import (
    export_project_to_repo, pull_source_from_repo, push_translation_to_repo,
)
from app.models.schemas import (
    GitHubExportRequest, GitHubExportResponse, GitHubPullResponse,
    GitHubPushRequest, GitHubPushResponse, GitHubStatusResponse,
)

router = APIRouter()


@router.post("/push", response_model=GitHubPushResponse)
async def push_to_github(request: GitHubPushRequest):
    try:
        result = await push_translation_to_repo(
            unit_id=request.unit_id,
            provider=request.provider,
            repo=request.repo,
            path=request.path,
            base=request.base,
            branch=request.branch,
            provenance_path=request.provenance_path,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return result


@router.post("/export-pr", response_model=GitHubExportResponse)
async def export_project_pr(request: GitHubExportRequest):
    try:
        result = await export_project_to_repo(
            project_id=request.project_id,
            provider=request.provider,
            repo=request.repo,
            path=request.path,
            format=request.format,
            base=request.base,
            branch=request.branch,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return result


@router.get("/pull", response_model=GitHubPullResponse)
async def pull_from_github(
    provider: str = Query("github"),
    repo: str = Query(...),
    path: str = Query(...),
    ref: str = Query("main"),
):
    try:
        result = await pull_source_from_repo(provider=provider, repo=repo, path=path, ref=ref)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return result


@router.get("/status", response_model=GitHubStatusResponse)
async def github_status(provider: str = Query("github")):
    """Reports whether `provider` is configured — never echoes back the
    token itself."""
    provider = provider.lower()
    if provider == "github":
        configured = bool(settings.github_token)
        return GitHubStatusResponse(
            provider=provider, configured=configured,
            api_base=settings.github_api_base,
            detail=None if configured else "set GITHUB_TOKEN (see .env.example)",
        )
    raise HTTPException(status_code=400, detail=f"Unknown repo provider: {provider!r}")
