"""API key enforcement — turns on the previously-unenforced
settings.api_key_required/api_key (see ROADMAP.md's Multi-Tenancy & Auth
section) now that the GitHub integration (app/api/github_integration.py)
can write pull requests into a dev team's own repo. A single Starlette
middleware rather than a Depends() on every router: it covers every
existing and future /api/ route without having to remember to add it
per-router.

Exemptions:
  - Anything outside /api/ (the Review Shell SPA, /health, /docs/openapi) —
    those aren't the surface this is protecting.
  - The TMS webhook (POST /api/v1/integrations/tms/webhook) — it already
    authenticates inbound calls via its own shared ?secret=, checked in
    app/api/tms.py; GitHub itself (not our caller) would be the one hitting
    that URL, and it has no way to send an X-API-Key header.

Off by default (API_KEY_REQUIRED=false) so existing local/dev setups and the
test suite are unaffected until a deployment opts in.
"""

import hmac

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.config import settings

_WEBHOOK_PATHS = {"/api/v1/integrations/tms/webhook"}


async def enforce_api_key(request: Request, call_next):
    if not settings.api_key_required:
        return await call_next(request)

    path = request.url.path
    if not path.startswith("/api/") or path in _WEBHOOK_PATHS:
        return await call_next(request)

    provided = request.headers.get("x-api-key", "")
    if not settings.api_key or not hmac.compare_digest(provided, settings.api_key):
        return JSONResponse(status_code=401, content={"detail": "missing or invalid X-API-Key"})

    return await call_next(request)
