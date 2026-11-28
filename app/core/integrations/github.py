"""GitHubIntegration — the first (and so far only) RepoIntegration provider.

Raw httpx against the GitHub REST API v3 (same bare-REST choice as
StrapiIntegration/CrowdinIntegration — no PyGithub/SDK dependency). `repo` is
always "{owner}/{name}". Auth is a classic PAT or GitHub App installation
token, sent as `Authorization: Bearer {token}`.

Endpoints used (base `https://api.github.com`, or a GitHub Enterprise Server
`https://{host}/api/v3` via GITHUB_API_BASE):
  GET   /repos/{repo}/contents/{path}?ref={ref}     pull_file (base64-decoded)
  GET   /repos/{repo}/git/ref/heads/{branch}         resolve a branch's head sha
  POST  /repos/{repo}/git/refs                       create a branch (422 if it exists -> reuse it)
  PUT   /repos/{repo}/contents/{path}                create/update one file (needs the blob's
                                                      current `sha` on the branch to update it)
  GET   /repos/{repo}/pulls?head={owner}:{branch}&base={base}   find an already-open PR from this branch
  POST  /repos/{repo}/pulls                          open one if none was found

open_pull_request is idempotent per branch name: calling it again with the
same `branch` pushes new commits onto the existing branch/PR rather than
failing or opening a second PR — the same "ensure, don't duplicate" shape
CrowdinIntegration.ensure_webhook already uses.
"""

import base64
from typing import Any, Dict, Optional

import httpx

from app.core.integrations.base import PullRequestResult, RepoFile, RepoIntegration

_API_VERSION = "2022-11-28"


class GitHubIntegration(RepoIntegration):
    provider = "github"

    def __init__(
        self,
        token: str,
        api_base: str = "https://api.github.com",
        commit_author_name: str = "",
        commit_author_email: str = "",
        timeout: float = 20.0,
    ):
        self.token = token
        self.api_base = api_base.rstrip("/")
        self.commit_author_name = commit_author_name
        self.commit_author_email = commit_author_email
        self.timeout = timeout

    # ── pull ──────────────────────────────────────────────────────────────

    async def pull_file(self, *, repo: str, path: str, ref: str) -> Optional[RepoFile]:
        try:
            raw = await self._request(
                "GET", f"/repos/{repo}/contents/{_quote_path(path)}", params={"ref": ref},
            )
        except LookupError:
            return None
        if isinstance(raw, list):
            raise ValueError(f"{path!r} on {repo}@{ref} is a directory, not a file")
        content_b64 = raw.get("content", "")
        try:
            content = base64.b64decode(content_b64).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(f"Could not decode {repo}/{path}@{ref} as UTF-8 text: {exc}") from exc
        return RepoFile(path=path, ref=ref, content=content, sha=raw.get("sha"))

    # ── push (PR-only) ────────────────────────────────────────────────────

    async def open_pull_request(
        self, *, repo: str, base: str, branch: str, title: str, body: str,
        files: Dict[str, str],
    ) -> PullRequestResult:
        base_sha = await self._branch_head_sha(repo, base)
        await self._ensure_branch(repo, branch, base_sha)

        for path, content in files.items():
            await self._put_file(repo, branch, path, content, base=base, title=title)

        existing = await self._find_open_pr(repo, branch, base)
        if existing:
            return PullRequestResult(
                number=existing["number"], url=existing["html_url"], branch=branch, created=False,
            )

        created = await self._request(
            "POST", f"/repos/{repo}/pulls",
            json={"title": title, "head": branch, "base": base, "body": body},
        )
        return PullRequestResult(number=created["number"], url=created["html_url"], branch=branch, created=True)

    # ── private ──────────────────────────────────────────────────────────

    async def _branch_head_sha(self, repo: str, branch: str) -> str:
        try:
            ref = await self._request("GET", f"/repos/{repo}/git/ref/heads/{branch}")
        except LookupError as exc:
            raise ValueError(f"Base branch {branch!r} not found on {repo}") from exc
        return ref["object"]["sha"]

    async def _ensure_branch(self, repo: str, branch: str, base_sha: str) -> None:
        try:
            await self._request("GET", f"/repos/{repo}/git/ref/heads/{branch}")
            return  # already exists — commits land on top of whatever's there
        except LookupError:
            pass
        try:
            await self._request(
                "POST", f"/repos/{repo}/git/refs",
                json={"ref": f"refs/heads/{branch}", "sha": base_sha},
            )
        except ValueError as exc:
            # A second caller may have created it between our GET and POST —
            # treat "Reference already exists" as success, not a failure.
            if "already exists" not in str(exc):
                raise

    async def _put_file(self, repo: str, branch: str, path: str, content: str, *, base: str, title: str) -> None:
        existing_sha: Optional[str] = None
        try:
            current = await self._request(
                "GET", f"/repos/{repo}/contents/{_quote_path(path)}", params={"ref": branch},
            )
            if isinstance(current, dict):
                existing_sha = current.get("sha")
        except LookupError:
            pass  # file doesn't exist on this branch yet — plain create

        payload: Dict[str, Any] = {
            "message": f"{title}\n\ncontent-provenance: {path}",
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if existing_sha:
            payload["sha"] = existing_sha
        if self.commit_author_name and self.commit_author_email:
            payload["committer"] = {"name": self.commit_author_name, "email": self.commit_author_email}
            payload["author"] = payload["committer"]

        await self._request("PUT", f"/repos/{repo}/contents/{_quote_path(path)}", json=payload)

    async def _find_open_pr(self, repo: str, branch: str, base: str) -> Optional[Dict[str, Any]]:
        owner = repo.split("/", 1)[0]
        prs = await self._request(
            "GET", f"/repos/{repo}/pulls",
            params={"head": f"{owner}:{branch}", "base": base, "state": "open"},
        )
        return prs[0] if prs else None

    async def _request(
        self, method: str, path: str, *,
        params: Optional[Dict[str, Any]] = None, json: Any = None,
    ) -> Any:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": _API_VERSION,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.request(
                    method, f"{self.api_base}{path}", headers=headers, params=params, json=json,
                )
                if resp.status_code == 404:
                    raise LookupError(f"GitHub {method} {path} -> 404")
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise ValueError(
                    f"GitHub rejected {method} {path}: "
                    f"{exc.response.status_code} {exc.response.text[:300]}"
                ) from exc
            except httpx.RequestError as exc:
                raise ValueError(f"Could not reach GitHub at {self.api_base}: {exc}") from exc
        if resp.status_code == 204 or not resp.content:
            return {}
        return resp.json()


def _quote_path(path: str) -> str:
    from urllib.parse import quote

    return quote(path.lstrip("/"), safe="/")
