"""Authentication, project-level authorization and auditing."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import read_token
from app.database.db import get_db
from app.models.models import AuditEvent, AuthorizedDomain, Project, Setting, User
from app.security.redact import redact_text

COOKIE = "traceforge_session"
DB = Annotated[Session, Depends(get_db)]


def current_user(request: Request, db: DB) -> User:
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else ""
    if not token:
        token = request.cookies.get(COOKIE, "")
        # A custom header cannot be sent cross-site without a CORS preflight, which blocks CSRF.
        if token and request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-traceforge") != "1":
            raise HTTPException(403, "Missing CSRF header")
    user = db.get(User, read_token(token) or 0) if token else None
    if user is None:
        raise HTTPException(401, "Sign in required")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def owned_project(project_id: int, user: CurrentUser, db: DB) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.owner_id != user.id:
        raise HTTPException(404, "Project not found")  # same answer for "not yours"
    return project


OwnedProject = Annotated[Project, Depends(owned_project)]


def owned(db: Session, model, ident: int, user: User):
    """Fetch any project child, enforcing ownership of its project."""
    row = db.get(model, ident)
    project = db.get(Project, row.project_id) if row else None
    if project is None or project.owner_id != user.id:
        raise HTTPException(404, f"{model.__name__} not found")
    return row


def project_domains(db: Session, project_id: int) -> list[AuthorizedDomain]:
    return list(db.scalars(select(AuthorizedDomain).where(AuthorizedDomain.project_id == project_id)))


def audit(db: Session, user_id: int | None, action: str, project_id: int | None = None, detail: str = "") -> None:
    db.add(AuditEvent(user_id=user_id, project_id=project_id, action=action, detail=redact_text(detail)[:1000]))


def user_settings(db: Session, user_id: int) -> dict:
    stored = {s.key: s.value for s in db.scalars(select(Setting).where(Setting.owner_id == user_id))}
    return {
        "ai_provider": stored.get("ai_provider", "builtin"),
        "ai_model": stored.get("ai_model", ""),
        "local_only": stored.get("local_only") == "true",
        "retention_days": int(stored.get("retention_days", "0")),
    }
