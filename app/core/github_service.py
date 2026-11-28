"""GitHub push/pull orchestration — the business logic behind
app/api/github_integration.py.

push_translation_to_repo mirrors cms_service.push_translation_to_cms: write
the translated text + its full ProvenanceRecord (as a sidecar JSON file) via
a pull request, record a context=GITHUB DeploymentRecord, then rebuild+save
the unit's provenance so the push itself becomes part of the provenance
chain. PR-only — see app/core/integrations/base.py's RepoIntegration
docstring for why there is no direct-commit path.

export_project_to_repo is the bulk counterpart: write one combined export
document (the same JSON or XLIFF bundle GET /api/v1/json/project/{id} and
GET /api/v1/xliff/project/{id} already produce) into the target repo as a
single file, via the same PR-only path. A dev team reviews the whole
project's translated content + provenance as one ordinary PR diff.

pull_source_from_repo deliberately stops at "fetched the text" — same split
as cms_service.pull_source_from_cms: fetching and deciding how to translate
are separate concerns, so this does NOT create a TranslationUnit itself.
"""

import json
from typing import Any, Dict, Optional

from app.core.config import settings
from app.core.database import get_db
from app.core.integrations.factory import get_repo_integration
from app.core.prov_builder import build_provenance_record
from app.models.schemas import DeploymentContext, DeploymentRecord
from app.provenance_json.json_service import build_json_document
from app.xliff.xliff_service import build_xliff_document


async def pull_source_from_repo(
    provider: Optional[str],
    repo: str,
    path: str,
    ref: str,
) -> Dict[str, Any]:
    integration = get_repo_integration(provider)
    file = await integration.pull_file(repo=repo, path=path, ref=ref)
    if file is None:
        raise LookupError(f"{repo}:{path}@{ref} not found")

    return {
        "provider": integration.provider,
        "repo": repo,
        "path": path,
        "ref": ref,
        "source_text": file.content,
        "source_id": f"github:{repo}:{path}@{ref}",
        "sha": file.sha,
    }


async def push_translation_to_repo(
    unit_id: str,
    provider: Optional[str],
    repo: str,
    path: str,
    base: Optional[str] = None,
    branch: Optional[str] = None,
    provenance_path: Optional[str] = None,
) -> Dict[str, Any]:
    db = get_db()
    unit = await db.get_translation_unit(unit_id)
    if not unit:
        raise LookupError(f"Translation unit {unit_id} not found")
    if not unit.target_text:
        raise ValueError(f"Translation unit {unit_id} has no target_text to push yet")

    prov = await db.get_provenance_by_unit(unit_id)
    if not prov:
        deps = await db.get_deployments_for_unit(unit_id)
        prov = await build_provenance_record(unit, deps)
        await db.save_provenance_record(prov)

    base = base or settings.github_base_branch
    branch = branch or f"content-provenance/{unit_id[:8]}"
    provenance_path = provenance_path or f"{path}.provenance.json"

    title = f"content-provenance: update {path}"
    body = (
        f"Automated content push from the AI Translation Provenance System.\n\n"
        f"- Translation unit: `{unit_id}`\n"
        f"- Language: `{unit.source_language}` -> `{unit.target_language}`\n"
        f"- Method: `{unit.translation_method}`\n"
        f"- Full provenance record: `{provenance_path}`\n"
    )

    integration = get_repo_integration(provider)
    pr = await integration.open_pull_request(
        repo=repo, base=base, branch=branch, title=title, body=body,
        files={
            path: unit.target_text,
            provenance_path: json.dumps(prov.model_dump(mode="json"), indent=2),
        },
    )

    location = f"github:{repo}:{path}@{branch}"
    dep = DeploymentRecord(
        translation_unit_id=unit_id,
        context=DeploymentContext.GITHUB,
        location=location,
        deployed_by=f"github-integration:{integration.provider}",
        metadata={
            "provider": integration.provider,
            "repo": repo,
            "path": path,
            "provenance_path": provenance_path,
            "base": base,
            "branch": branch,
            "pull_request_number": pr.number,
            "pull_request_url": pr.url,
        },
    )
    await db.save_deployment_record(dep)

    # Rebuild provenance now that a new deployment exists — same gap every
    # other deploy-adjacent path (CMS push, record_deployment) guards against.
    all_deps = await db.get_deployments_for_unit(unit_id)
    prov_record = await build_provenance_record(unit, all_deps)
    await db.save_provenance_record(prov_record)

    return {
        "deployment_id": dep.id,
        "provider": integration.provider,
        "repo": repo,
        "path": path,
        "provenance_path": provenance_path,
        "base": base,
        "branch": branch,
        "pull_request_number": pr.number,
        "pull_request_url": pr.url,
        "pull_request_created": pr.created,
    }


async def export_project_to_repo(
    project_id: str,
    provider: Optional[str],
    repo: str,
    path: str,
    format: str = "json",
    base: Optional[str] = None,
    branch: Optional[str] = None,
) -> Dict[str, Any]:
    format = format.lower()
    if format not in ("json", "xliff"):
        raise ValueError(f"Unknown export format: {format!r} (known: json, xliff)")

    db = get_db()
    project = await db.get_project(project_id)
    if not project:
        raise LookupError(f"Project {project_id} not found")

    units = [await db.get_translation_unit(uid) for uid in project.translation_units]
    units = [u for u in units if u]
    if not units:
        raise ValueError("No translation units found in project")

    prov_records = {u.id: await db.get_provenance_by_unit(u.id) for u in units}
    prov_records = {k: v for k, v in prov_records.items() if v}
    deps = {u.id: await db.get_deployments_for_unit(u.id) for u in units}
    versions = {u.id: await db.list_translation_unit_versions(u.id) for u in units}

    if format == "json":
        doc = build_json_document(
            units=units, provenance_records=prov_records, deployments=deps,
            versions=versions, project_name=project.name, doc_id=project_id,
        )
        content = json.dumps(doc, indent=2)
    else:
        content = build_xliff_document(
            units=units, provenance_records=prov_records, deployments=deps,
            versions=versions, project_name=project.name, doc_id=project_id,
        )

    base = base or settings.github_base_branch
    branch = branch or f"content-provenance/export-{project_id[:8]}"
    title = f"content-provenance: export project {project.name!r}"
    body = (
        f"Automated project export from the AI Translation Provenance System.\n\n"
        f"- Project: `{project.name}` (`{project_id}`)\n"
        f"- Units exported: {len(units)}\n"
        f"- Format: `{format}`\n"
    )

    integration = get_repo_integration(provider)
    pr = await integration.open_pull_request(
        repo=repo, base=base, branch=branch, title=title, body=body,
        files={path: content},
    )

    return {
        "provider": integration.provider,
        "repo": repo,
        "path": path,
        "format": format,
        "unit_count": len(units),
        "base": base,
        "branch": branch,
        "pull_request_number": pr.number,
        "pull_request_url": pr.url,
        "pull_request_created": pr.created,
    }
