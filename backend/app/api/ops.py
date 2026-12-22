"""Automation Studio and the GitHub project manager."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import delete, select

from app.api.deps import DB, CurrentUser, OwnedProject, audit, owned
from app.core.config import get_settings
from app.generators.openapi import build_openapi, to_markdown, to_yaml
from app.models import models as m
from app.schemas.schemas import DecisionIn, PublishIn, WorkflowIn
from app.services import automation, github
from app.services.capture import project_endpoints

router = APIRouter(prefix="/api")


def _owned_workflow(db, workflow_id: int, user) -> m.Workflow:
    return owned(db, m.Workflow, workflow_id, user)


def _validate(data: WorkflowIn) -> None:
    try:
        automation.order_nodes(data.nodes, data.edges)
    except (KeyError, TypeError) as exc:
        raise HTTPException(400, "Each node needs an id and type; each edge a source and target") from exc


@router.get("/projects/{project_id}/automation", tags=["automation"])
def workflows(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.Workflow).where(m.Workflow.project_id == project.id).order_by(m.Workflow.id.desc()))
    return [r.as_dict() for r in rows]


@router.post("/projects/{project_id}/automation", tags=["automation"], status_code=201)
def create_workflow(data: WorkflowIn, project: OwnedProject, user: CurrentUser, db: DB):
    _validate(data)
    row = m.Workflow(project_id=project.id, **data.model_dump())
    db.add(row)
    audit(db, user.id, "workflow.create", project.id, data.name)
    db.commit()
    return row.as_dict()


@router.put("/automation/{workflow_id}", tags=["automation"])
def update_workflow(workflow_id: int, data: WorkflowIn, user: CurrentUser, db: DB):
    row = _owned_workflow(db, workflow_id, user)
    _validate(data)
    for key, value in data.model_dump().items():
        setattr(row, key, value)
    audit(db, user.id, "workflow.update", row.project_id, f"{data.name}; interval={data.interval_minutes}")
    db.commit()
    return row.as_dict()


@router.delete("/automation/{workflow_id}", tags=["automation"], status_code=204)
def delete_workflow(workflow_id: int, user: CurrentUser, db: DB):
    _owned_workflow(db, workflow_id, user)
    db.execute(delete(m.Workflow).where(m.Workflow.id == workflow_id))
    db.commit()


@router.post("/automation/{workflow_id}/run", tags=["automation"], status_code=202)
async def run_workflow(workflow_id: int, user: CurrentUser, db: DB):
    workflow = _owned_workflow(db, workflow_id, user)
    run = automation.start_run(db, workflow)
    audit(db, user.id, "workflow.run", workflow.project_id, workflow.name)
    db.commit()
    automation.launch(run.id)
    return run.as_dict()


@router.get("/automation/{workflow_id}/runs", tags=["automation"])
def runs(workflow_id: int, user: CurrentUser, db: DB):
    _owned_workflow(db, workflow_id, user)
    rows = db.scalars(select(m.WorkflowRun).where(m.WorkflowRun.workflow_id == workflow_id)
                      .order_by(m.WorkflowRun.id.desc()).limit(30))
    return [r.as_dict() for r in rows]


def _owned_run(db, run_id: int, user) -> m.WorkflowRun:
    run = db.get(m.WorkflowRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    _owned_workflow(db, run.workflow_id, user)
    return run


@router.get("/automation/runs/{run_id}", tags=["automation"])
def run_detail(run_id: int, user: CurrentUser, db: DB):
    return _owned_run(db, run_id, user).as_dict()


@router.post("/automation/runs/{run_id}/decision", tags=["automation"])
async def decision(run_id: int, data: DecisionIn, user: CurrentUser, db: DB):
    run = _owned_run(db, run_id, user)
    if run.status != "waiting":
        raise HTTPException(409, "This run is not waiting for approval")
    automation.decide(db, run, data.approve)
    audit(db, user.id, "workflow.approve" if data.approve else "workflow.reject", detail=f"run {run.id}")
    db.commit()
    if data.approve:
        automation.launch(run.id)
    return run.as_dict()


@router.get("/automation/{workflow_id}/script", tags=["automation"])
def script(workflow_id: int, user: CurrentUser, db: DB):
    workflow = _owned_workflow(db, workflow_id, user)
    return Response(automation.export_script(workflow), media_type="text/x-python",
                    headers={"Content-Disposition": f'attachment; filename="workflow-{workflow.id}.py"'})


# ---------------------------------------------------------------- GitHub

def _repository_files(db, project: m.Project) -> dict[str, str]:
    """Latest SDK per language plus documentation. Captures are never included."""
    files: dict[str, str] = {}
    latest = {s.language: s for s in db.scalars(select(m.SDK).where(m.SDK.project_id == project.id).order_by(m.SDK.id))}
    for language, sdk in latest.items():
        root = Path(sdk.path)
        if root.is_dir():
            for path in sorted(root.rglob("*")):
                parts = path.relative_to(root).parts
                if path.is_file() and not {"node_modules", "__pycache__", "out", "bin", "obj", "target"} & set(parts):
                    files[f"sdks/{language}/{'/'.join(parts)}"] = path.read_text(encoding="utf-8")
    endpoints = project_endpoints(db, project.id)
    if endpoints:
        document = build_openapi(f"{project.name} API", endpoints)
        files["docs/openapi.yaml"], files["docs/API.md"] = to_yaml(document), to_markdown(document)
    if files:
        languages = "\n".join(f"- [{l}](sdks/{l}/README.md) {s.version}" for l, s in latest.items())
        files["README.md"] = f"# {project.name}\n\n{project.description}\n\nGenerated with TraceForge.\n\n## Clients\n\n{languages}\n"
        files[".gitignore"] = ".env\n.env.*\n!.env.example\n*.har\nnode_modules/\n__pycache__/\n"
        files["CHANGELOG.md"] = "# Changelog\n\n" + "".join(
            f"- {r.created_at:%Y-%m-%d}: {r.summary.get('total', 0)} API change(s), {r.summary.get('Breaking', 0)} breaking\n"
            for r in db.scalars(select(m.ChangeReport).where(m.ChangeReport.project_id == project.id, m.ChangeReport.approved.is_(True))))
    return files


@router.get("/github/status", tags=["github"])
async def github_status(user: CurrentUser):
    try:
        return await github.status()
    except github.GitHubError as exc:
        return {"git": False, "gh": False, "authenticated": False, "account": "", "setup": [str(exc)]}


@router.get("/projects/{project_id}/github/preview", tags=["github"])
def preview(project: OwnedProject, db: DB):
    files = _repository_files(db, project)
    return {"files": [{"path": p, "bytes": len(c.encode())} for p, c in sorted(files.items())],
            "problems": github.check_publishable(files)}


@router.post("/projects/{project_id}/github/publish", tags=["github"])
async def publish(data: PublishIn, project: OwnedProject, user: CurrentUser, db: DB):
    if not data.approved:
        raise HTTPException(409, "Review the file list and visibility, then approve publishing")
    files = _repository_files(db, project)
    if not files:
        raise HTTPException(400, "Nothing to publish yet: generate an SDK or documentation first")
    audit(db, user.id, "github.publish", project.id, f"{data.repo} ({data.visibility})")
    db.commit()
    directory = get_settings().data_dir / "github" / f"project-{project.id}"
    return await github.publish(directory, files, data.repo, data.visibility, data.description,
                                data.message, create=True, tag=data.tag)
