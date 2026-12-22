"""API Playground, Security Center and Change Intelligence."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, OwnedProject, audit, owned, project_domains
from app.engines.diff import compare, summarize
from app.engines.extract import extract
from app.engines.scan import SEVERITIES, scan_code, scan_dependencies, scan_traffic
from app.generators.sdk import generate, write_files
from app.models import models as m
from app.schemas.schemas import CodeScanIn, CompareIn, ExportIn, FindingUpdate, SandboxIn, SavedIn, SendIn, VariableIn
from app.security import sandbox
from app.security.redact import redact_url
from app.services import playground
from app.services.automation import store_findings
from app.services.capture import capture_rows, project_endpoints

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------- Playground

def _variables(db, project_id: int) -> tuple[dict, set]:
    rows = list(db.scalars(select(m.EnvironmentVariable).where(m.EnvironmentVariable.project_id == project_id)))
    return {r.name: r.value for r in rows}, {r.value for r in rows if r.secret}


@router.post("/projects/{project_id}/playground/send", tags=["testing"])
async def send(data: SendIn, project: OwnedProject, user: CurrentUser, db: DB):
    variables, secrets = _variables(db, project.id)
    definition = data.request.model_dump()
    key = (user.id, data.request_id) if data.request_id else None
    try:
        response = await playground.send(definition, variables, secrets, project_domains(db, project.id),
                                         data.confirm_destructive, key)
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.add(m.TestExecution(project_id=project.id, saved_request_id=data.saved_request_id, method=response["method"],
                           url=response["url"], status=response["status"], duration_ms=response["duration_ms"],
                           assertions=response["assertions"], passed=response["passed"]))
    audit(db, user.id, "playground.send", project.id, f"{response['method']} {response['url']}")
    db.commit()
    return response


@router.post("/playground/cancel/{request_id}", tags=["testing"])
def cancel(request_id: str, user: CurrentUser):
    return {"cancelled": playground.cancel((user.id, request_id))}


@router.get("/projects/{project_id}/playground/history", tags=["testing"])
def history(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.TestExecution).where(m.TestExecution.project_id == project.id)
                      .order_by(m.TestExecution.id.desc()).limit(100))
    return [r.as_dict() for r in rows]


@router.get("/projects/{project_id}/playground/saved", tags=["testing"])
def saved(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.SavedRequest).where(m.SavedRequest.project_id == project.id)
                      .order_by(m.SavedRequest.collection, m.SavedRequest.name))
    return [r.as_dict() for r in rows]


@router.post("/projects/{project_id}/playground/saved", tags=["testing"], status_code=201)
def save(data: SavedIn, project: OwnedProject, db: DB):
    definition = data.request.model_dump()
    definition["url"] = redact_url(definition["url"]) if "{{" not in definition["url"] else definition["url"]
    # Literal credentials are not stored; use {{variables}} for them.
    if definition["auth"].get("token") and "{{" not in definition["auth"]["token"]:
        definition["auth"]["token"] = ""
    definition["headers"] = [[k, "" if k.lower() in ("authorization", "cookie", "x-api-key") and "{{" not in v else v]
                             for k, v in definition["headers"]]
    row = m.SavedRequest(project_id=project.id, name=data.name, collection=data.collection, definition=definition)
    db.add(row)
    db.commit()
    return row.as_dict()


@router.delete("/saved/{saved_id}", tags=["testing"], status_code=204)
def delete_saved(saved_id: int, user: CurrentUser, db: DB):
    db.delete(owned(db, m.SavedRequest, saved_id, user))
    db.commit()


@router.get("/projects/{project_id}/variables", tags=["testing"])
def variables(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.EnvironmentVariable).where(m.EnvironmentVariable.project_id == project.id))
    return [{"id": r.id, "name": r.name, "secret": r.secret, "value": "••••••••" if r.secret else r.value} for r in rows]


@router.put("/projects/{project_id}/variables", tags=["testing"])
def set_variable(data: VariableIn, project: OwnedProject, user: CurrentUser, db: DB):
    row = db.scalar(select(m.EnvironmentVariable).where(
        m.EnvironmentVariable.project_id == project.id, m.EnvironmentVariable.name == data.name))
    if row is None:
        row = m.EnvironmentVariable(project_id=project.id, name=data.name, value="")
        db.add(row)
    row.value, row.secret = data.value, data.secret
    audit(db, user.id, "variable.set", project.id, data.name)
    db.commit()
    return {"id": row.id, "name": row.name, "secret": row.secret}


@router.delete("/variables/{variable_id}", tags=["testing"], status_code=204)
def delete_variable(variable_id: int, user: CurrentUser, db: DB):
    db.delete(owned(db, m.EnvironmentVariable, variable_id, user))
    db.commit()


@router.post("/playground/export", tags=["testing"])
def export(data: ExportIn, user: CurrentUser):
    return {"code": playground.export_code(data.request.model_dump(), data.language)}


# ---------------------------------------------------------------- Security Center

@router.post("/projects/{project_id}/security/scan", tags=["security"])
def scan(project: OwnedProject, user: CurrentUser, db: DB):
    requests = list(db.scalars(select(m.Request).join(m.CaptureSession)
                               .where(m.CaptureSession.project_id == project.id)).unique())
    findings = scan_traffic(requests)
    for sdk in db.scalars(select(m.SDK).where(m.SDK.project_id == project.id)):
        root = Path(sdk.path)
        if root.is_dir():
            files = {f"{sdk.language}/{p.relative_to(root).as_posix()}": p.read_text(encoding="utf-8", errors="ignore")
                     for p in root.rglob("*") if p.is_file() and "test" not in p.name.lower() and p.stat().st_size < 500_000}
            findings += scan_code(files)
    added = store_findings(db, project.id, findings)
    audit(db, user.id, "security.scan", project.id, f"{len(findings)} findings")
    db.commit()
    return {"requests": len(requests), "findings": len(findings), "new": added}


@router.post("/projects/{project_id}/security/code", tags=["security"])
def code(data: CodeScanIn, project: OwnedProject, db: DB):
    findings = scan_code({data.filename: data.content})
    added = store_findings(db, project.id, findings)
    db.commit()
    return {"findings": len(findings), "new": added}


@router.post("/projects/{project_id}/security/dependencies", tags=["security"])
async def dependencies(data: CodeScanIn, project: OwnedProject, user: CurrentUser, db: DB):
    result = await scan_dependencies(data.filename, data.content)
    added = store_findings(db, project.id, result["findings"])
    audit(db, user.id, "security.dependencies", project.id, f"{result['checked']} packages sent to OSV")
    db.commit()
    return {"checked": result["checked"], "findings": len(result["findings"]), "new": added}


@router.get("/projects/{project_id}/security/findings", tags=["security"])
def findings(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.Finding).where(m.Finding.project_id == project.id))
    return sorted((r.as_dict() for r in rows), key=lambda f: (f["status"] != "open", SEVERITIES.index(f["severity"]), -f["id"]))


@router.patch("/findings/{finding_id}", tags=["security"])
def update_finding(finding_id: int, data: FindingUpdate, user: CurrentUser, db: DB):
    finding = owned(db, m.Finding, finding_id, user)
    finding.status = data.status
    audit(db, user.id, f"finding.{data.status}", finding.project_id, finding.title)
    db.commit()
    return finding.as_dict()


@router.get("/security/sandbox", tags=["security"])
async def sandbox_status(user: CurrentUser):
    return await sandbox.status()


@router.post("/sdks/{sdk_id}/sandbox", tags=["security"])
async def run_sandbox(sdk_id: int, data: SandboxIn, user: CurrentUser, db: DB):
    sdk = owned(db, m.SDK, sdk_id, user)
    if not data.approved:
        raise HTTPException(409, "Running generated code needs your approval")
    audit(db, user.id, "sandbox.run", sdk.project_id, f"{sdk.language}, network={'on' if data.allow_network else 'off'}")
    db.commit()
    return await sandbox.run_tests(Path(sdk.path), sdk.language, data.allow_network)


# ---------------------------------------------------------------- Change Intelligence

@router.post("/projects/{project_id}/changes", tags=["changes"], status_code=201)
def create_report(data: CompareIn, project: OwnedProject, user: CurrentUser, db: DB):
    for capture_id in (data.base_capture_id, data.head_capture_id):
        capture = db.get(m.CaptureSession, capture_id)
        if not capture or capture.project_id != project.id:
            raise HTTPException(404, "Capture not found")
    if data.base_capture_id == data.head_capture_id:
        raise HTTPException(400, "Pick two different captures")
    changes = compare(extract(capture_rows(db, [data.base_capture_id])), extract(capture_rows(db, [data.head_capture_id])))
    report = m.ChangeReport(project_id=project.id, **data.model_dump(), changes=changes, summary=summarize(changes))
    db.add(report)
    audit(db, user.id, "changes.compare", project.id, f"{len(changes)} changes")
    db.commit()
    return report.as_dict()


@router.get("/projects/{project_id}/changes", tags=["changes"])
def reports(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.ChangeReport).where(m.ChangeReport.project_id == project.id).order_by(m.ChangeReport.id.desc()))
    return [r.as_dict() for r in rows]


@router.post("/changes/{report_id}/approve", tags=["changes"])
def approve(report_id: int, user: CurrentUser, db: DB):
    """The human approval step: regenerate every SDK language the project already has."""
    report = owned(db, m.ChangeReport, report_id, user)
    project = db.get(m.Project, report.project_id)
    previous = list(db.scalars(select(m.SDK).where(m.SDK.project_id == project.id).order_by(m.SDK.id)))
    latest = {sdk.language: sdk for sdk in previous}
    endpoints = project_endpoints(db, project.id)
    head = {(e["method"], e["host"], e["path_template"])
            for e in extract(capture_rows(db, [report.head_capture_id]))}
    base_only = {(c["method"], c["host"], c["path"]) for c in report.changes
                 if c["type"] in ("removed_endpoint", "method_changed")}
    # Regenerate from the newer capture's shapes, keeping endpoints it did not visit.
    newest = {(e["method"], e["host"], e["path_template"]): e for e in endpoints}
    for item in extract(capture_rows(db, [report.head_capture_id])):
        key = (item["method"], item["host"], item["path_template"])
        current = newest.get(key, {})
        newest[key] = {**current, **item, "id": current.get("id", 0),
                       "response_schemas": {str(s): b for s, b in item["response_schemas"].items()}}
    selected = [e for key, e in newest.items() if key in head or key not in base_only]
    created = []
    for language, sdk in latest.items():
        files, ir = generate(project.name, selected, language)
        count = sum(s.language == language for s in previous)
        record = m.SDK(project_id=project.id, language=language, path="", version=f"0.{count + 1}.0",
                       operations=[o["name"] for o in ir["operations"]])
        db.add(record)
        db.flush()
        folder = Path(sdk.path).parent / f"{language}-{record.id}"
        write_files(folder, files)
        record.path = str(folder)
        created.append({"id": record.id, "language": language, "version": record.version})
    report.approved = True
    audit(db, user.id, "changes.approve", project.id, f"regenerated {len(created)} SDK(s)")
    db.commit()
    return {"regenerated": created}
