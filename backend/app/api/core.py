"""Accounts, overview, projects, authorized domains and settings."""

import io
import json
import shutil
import time
import zipfile
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import delete, func, select

from app.ai.providers import PROVIDERS
from app.api.deps import DB, COOKIE, CurrentUser, OwnedProject, audit, user_settings
from app.core.config import get_settings
from app.core.security import create_token, hash_password, verify_password
from app.engines.har import to_har
from app.generators.openapi import build_openapi, to_markdown, to_yaml
from app.models import models as m
from app.schemas.schemas import Credentials, DomainIn, ProjectIn, SettingsIn
from app.services.capture import project_endpoints

router = APIRouter(prefix="/api")
_attempts: dict[str, list[float]] = defaultdict(list)


def _session(response: Response, user: m.User) -> dict:
    token = create_token(user.id)
    settings = get_settings()
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=settings.cookie_secure,
                        max_age=settings.session_hours * 3600)
    return {"token": token, "user": {"id": user.id, "email": user.email}}


@router.post("/auth/register", tags=["auth"], status_code=201)
def register(data: Credentials, response: Response, db: DB):
    if not get_settings().allow_registration and db.scalar(select(func.count(m.User.id))):
        raise HTTPException(403, "Registration is disabled")
    email = data.email.lower()
    if db.scalar(select(m.User).where(m.User.email == email)):
        raise HTTPException(409, "An account with this e-mail already exists")
    user = m.User(email=email, password_hash=hash_password(data.password))
    db.add(user)
    db.flush()
    audit(db, user.id, "auth.register")
    db.commit()
    return _session(response, user)


@router.post("/auth/login", tags=["auth"])
def login(data: Credentials, response: Response, db: DB):
    email, now = data.email.lower(), time.monotonic()
    _attempts[email] = [t for t in _attempts[email] if now - t < 300]
    if len(_attempts[email]) >= 8:
        raise HTTPException(429, "Too many attempts. Wait a few minutes.")
    user = db.scalar(select(m.User).where(m.User.email == email))
    if not user or not verify_password(data.password, user.password_hash):
        _attempts[email].append(now)
        audit(db, user.id if user else None, "auth.failed")
        db.commit()
        raise HTTPException(401, "Wrong e-mail or password")
    _attempts.pop(email, None)
    audit(db, user.id, "auth.login")
    db.commit()
    return _session(response, user)


@router.post("/auth/logout", tags=["auth"])
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/auth/me", tags=["auth"])
def me(user: CurrentUser):
    return {"id": user.id, "email": user.email}


@router.post("/auth/token", tags=["auth"])
def api_token(user: CurrentUser, db: DB):
    """A bearer token for scripts exported by Automation Studio."""
    audit(db, user.id, "auth.token_issued")
    db.commit()
    return {"token": create_token(user.id), "hours": get_settings().session_hours}


@router.get("/overview", tags=["overview"])
def overview(user: CurrentUser, db: DB):
    projects = list(db.scalars(select(m.Project).where(m.Project.owner_id == user.id).order_by(m.Project.id.desc())))
    ids = [p.id for p in projects]
    count = lambda model: db.scalar(select(func.count(model.id)).where(model.project_id.in_(ids))) or 0
    traffic = (select(m.Response.status, m.Request.started_at).join(m.Request, m.Response.request_id == m.Request.id)
               .join(m.CaptureSession, m.Request.capture_id == m.CaptureSession.id).where(m.CaptureSession.project_id.in_(ids)))
    success = failed = 0
    start = m.utcnow().date() - timedelta(days=13)
    days = {(start + timedelta(days=i)).isoformat(): {"ok": 0, "failed": 0} for i in range(14)}
    for status, at in db.execute(traffic):
        ok = 0 < status < 400
        success += ok
        failed += not ok
        if day := days.get(at.date().isoformat()):
            day["ok" if ok else "failed"] += 1
    captures = db.scalars(select(m.CaptureSession).where(m.CaptureSession.project_id.in_(ids)).order_by(m.CaptureSession.id.desc()).limit(6))
    names = {p.id: p.name for p in projects}
    events = db.scalars(select(m.AuditEvent).where(m.AuditEvent.user_id == user.id).order_by(m.AuditEvent.id.desc()).limit(10))
    return {
        "projects": len(projects), "endpoints": count(m.Endpoint), "successful": success, "failed": failed,
        "sdks": count(m.SDK),
        "findings": db.scalar(select(func.count(m.Finding.id)).where(m.Finding.project_id.in_(ids), m.Finding.status == "open")) or 0,
        "recent_captures": [{**c.as_dict(), "project": names[c.project_id]} for c in captures],
        "recent_projects": [p.as_dict() for p in projects[:5]],
        "activity": [{"day": d, **v} for d, v in days.items()],
        "events": [e.as_dict() for e in events],
    }


@router.get("/projects", tags=["projects"])
def list_projects(user: CurrentUser, db: DB):
    rows = db.scalars(select(m.Project).where(m.Project.owner_id == user.id).order_by(m.Project.id.desc()))
    result = []
    for project in rows:
        result.append({
            **project.as_dict(),
            "endpoints": db.scalar(select(func.count(m.Endpoint.id)).where(m.Endpoint.project_id == project.id)),
            "captures": db.scalar(select(func.count(m.CaptureSession.id)).where(m.CaptureSession.project_id == project.id)),
        })
    return result


@router.post("/projects", tags=["projects"], status_code=201)
def create_project(data: ProjectIn, user: CurrentUser, db: DB):
    project = m.Project(owner_id=user.id, **data.model_dump())
    db.add(project)
    db.flush()
    audit(db, user.id, "project.create", project.id, data.name)
    db.commit()
    return project.as_dict()


@router.put("/projects/{project_id}", tags=["projects"])
def update_project(data: ProjectIn, project: OwnedProject, db: DB):
    project.name, project.description = data.name, data.description
    db.commit()
    return project.as_dict()


@router.delete("/projects/{project_id}", tags=["projects"], status_code=204)
def delete_project(project: OwnedProject, user: CurrentUser, db: DB):
    """Secure deletion: cascades to every child and removes generated files."""
    shutil.rmtree(get_settings().generated_dir / f"project-{project.id}", ignore_errors=True)
    shutil.rmtree(get_settings().data_dir / "github" / f"project-{project.id}", ignore_errors=True)
    db.execute(delete(m.Project).where(m.Project.id == project.id))
    audit(db, user.id, "project.delete", project.id, project.name)
    db.commit()


@router.get("/projects/{project_id}/export", tags=["projects"])
def export_project(project: OwnedProject, user: CurrentUser, db: DB):
    """ZIP with the redacted inventory, OpenAPI, documentation, HAR and findings."""
    endpoints = project_endpoints(db, project.id)
    document = build_openapi(project.name, endpoints)
    requests = db.scalars(select(m.Request).join(m.CaptureSession).where(m.CaptureSession.project_id == project.id)
                          .order_by(m.Request.id).limit(5000)).unique()
    findings = [f.as_dict() for f in db.scalars(select(m.Finding).where(m.Finding.project_id == project.id))]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("project.json", json.dumps(project.as_dict("owner_id"), indent=2))
        archive.writestr("endpoints.json", json.dumps(endpoints, indent=2))
        archive.writestr("openapi.yaml", to_yaml(document))
        archive.writestr("API.md", to_markdown(document))
        archive.writestr("findings.json", json.dumps(findings, indent=2))
        archive.writestr("traffic.redacted.har", json.dumps(to_har(requests), indent=2))
        archive.writestr("README.txt", "Secrets were redacted automatically. Review for personal data before sharing.\n")
    audit(db, user.id, "project.export", project.id)
    db.commit()
    return Response(buffer.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="traceforge-project-{project.id}.zip"'})


@router.get("/projects/{project_id}/domains", tags=["domains"])
def list_domains(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.AuthorizedDomain).where(m.AuthorizedDomain.project_id == project.id))
    return [d.as_dict() for d in rows]


@router.post("/projects/{project_id}/domains", tags=["domains"], status_code=201)
def add_domain(data: DomainIn, project: OwnedProject, user: CurrentUser, db: DB):
    if not data.attested:
        raise HTTPException(400, "Confirm that you are authorized to analyze this domain")
    exists = db.scalar(select(m.AuthorizedDomain).where(
        m.AuthorizedDomain.project_id == project.id, m.AuthorizedDomain.hostname == data.hostname,
        m.AuthorizedDomain.port == data.port))
    if exists:
        raise HTTPException(409, "This domain is already listed")
    domain = m.AuthorizedDomain(project_id=project.id, **data.model_dump())
    db.add(domain)
    audit(db, user.id, "domain.authorize", project.id, f"{data.hostname}:{data.port or 'web'}")
    db.commit()
    return domain.as_dict()


@router.delete("/projects/{project_id}/domains/{domain_id}", tags=["domains"], status_code=204)
def remove_domain(domain_id: int, project: OwnedProject, user: CurrentUser, db: DB):
    domain = db.get(m.AuthorizedDomain, domain_id)
    if not domain or domain.project_id != project.id:
        raise HTTPException(404, "Domain not found")
    audit(db, user.id, "domain.revoke", project.id, domain.hostname)
    db.delete(domain)
    db.commit()


@router.get("/settings", tags=["settings"])
def read_settings(user: CurrentUser, db: DB):
    config = get_settings()
    return {
        **user_settings(db, user.id),
        "providers": [{"name": n, "label": c.label, "local": c.local, "configured": c().configured(),
                       "default_model": c().default_model()} for n, c in PROVIDERS.items()],
        "server": {"local_only_forced": config.local_only, "local_targets": sorted(f"{h}:{p}" for h, p in config.local_target_set),
                   "requests_per_minute": config.requests_per_minute, "browser_headless": config.browser_headless,
                   "database": config.db_url.split(":", 1)[0]},
    }


@router.put("/settings", tags=["settings"])
def write_settings(data: SettingsIn, user: CurrentUser, db: DB):
    if data.ai_provider and data.ai_provider not in ("builtin", *PROVIDERS):
        raise HTTPException(400, "Unknown AI provider")
    for key, value in data.model_dump(exclude_none=True).items():
        text = str(value).lower() if isinstance(value, bool) else str(value)
        row = db.scalar(select(m.Setting).where(m.Setting.owner_id == user.id, m.Setting.key == key))
        if row:
            row.value = text
        else:
            db.add(m.Setting(owner_id=user.id, key=key, value=text))
    audit(db, user.id, "settings.update", detail=", ".join(data.model_dump(exclude_none=True)))
    db.commit()
    return user_settings(db, user.id)


def purge_expired(db, user_id: int) -> int:
    """Delete captures older than the user's retention period."""
    days = user_settings(db, user_id)["retention_days"]
    if not days:
        return 0
    projects = select(m.Project.id).where(m.Project.owner_id == user_id)
    result = db.execute(delete(m.CaptureSession).where(
        m.CaptureSession.project_id.in_(projects), m.CaptureSession.created_at < m.utcnow() - timedelta(days=days)))
    if result.rowcount:
        audit(db, user_id, "retention.purge", detail=f"{result.rowcount} capture(s)")
    return result.rowcount


@router.post("/settings/purge", tags=["settings"])
def purge(user: CurrentUser, db: DB):
    removed = purge_expired(db, user.id)
    db.commit()
    return {"removed": removed}


@router.get("/audit", tags=["settings"])
def audit_log(user: CurrentUser, db: DB, limit: int = 100):
    rows = db.scalars(select(m.AuditEvent).where(m.AuditEvent.user_id == user.id)
                      .order_by(m.AuditEvent.id.desc()).limit(min(limit, 500)))
    return [r.as_dict() for r in rows]
