from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.db import Base, EncryptedText


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Entity(Base):
    __abstract__ = True
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    def as_dict(self, *exclude: str) -> dict:
        data = {c.name: getattr(self, c.name) for c in self.__table__.columns if c.name not in exclude}
        return {k: (v.isoformat() + "Z" if isinstance(v, datetime) else v) for k, v in data.items()}


def fk(target: str, nullable: bool = False):
    return mapped_column(ForeignKey(target, ondelete="CASCADE"), index=True, nullable=nullable)


class User(Entity):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))


class Project(Entity):
    __tablename__ = "projects"
    owner_id: Mapped[int] = fk("users.id")
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")


class AuthorizedDomain(Entity):
    __tablename__ = "authorized_domains"
    __table_args__ = (UniqueConstraint("project_id", "hostname", "port"),)
    project_id: Mapped[int] = fk("projects.id")
    hostname: Mapped[str] = mapped_column(String(253))
    port: Mapped[int] = mapped_column(Integer, default=0)  # 0 = default web ports
    attested: Mapped[bool] = mapped_column(Boolean, default=False)


class BrowserSession(Entity):
    __tablename__ = "browser_sessions"
    project_id: Mapped[int] = fk("projects.id")
    start_url: Mapped[str] = mapped_column(Text)
    objective: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CaptureSession(Entity):
    __tablename__ = "capture_sessions"
    project_id: Mapped[int] = fk("projects.id")
    browser_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("browser_sessions.id", ondelete="SET NULL"), index=True, nullable=True
    )
    name: Mapped[str] = mapped_column(String(160))
    source: Mapped[str] = mapped_column(String(20), default="browser")


class Request(Entity):
    __tablename__ = "requests"
    __table_args__ = (Index("ix_requests_capture_id_id", "capture_id", "id"), Index("ix_requests_host_path", "host", "path"))
    capture_id: Mapped[int] = fk("capture_sessions.id")
    method: Mapped[str] = mapped_column(String(10))
    url: Mapped[str] = mapped_column(Text)
    scheme: Mapped[str] = mapped_column(String(8), default="https")
    host: Mapped[str] = mapped_column(String(300))
    path: Mapped[str] = mapped_column(String(2000))
    query: Mapped[list] = mapped_column(JSON, default=list)
    headers: Mapped[dict] = mapped_column(JSON, default=dict)
    body: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    resource_type: Mapped[str] = mapped_column(String(30), default="other")
    initiator: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    response: Mapped["Response | None"] = relationship(uselist=False, cascade="all, delete-orphan", lazy="joined")


class Response(Entity):
    __tablename__ = "responses"
    __table_args__ = (Index("ix_responses_status", "status"),)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), unique=True, index=True)
    status: Mapped[int] = mapped_column(Integer, default=0)  # 0 = no response
    headers: Mapped[dict] = mapped_column(JSON, default=dict)
    body: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    content_type: Mapped[str] = mapped_column(String(200), default="")
    size: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[float] = mapped_column(Float, default=0)
    failure: Mapped[str] = mapped_column(Text, default="")


class Endpoint(Entity):
    __tablename__ = "endpoints"
    __table_args__ = (UniqueConstraint("project_id", "method", "host", "path_template"),)
    project_id: Mapped[int] = fk("projects.id")
    method: Mapped[str] = mapped_column(String(10))
    scheme: Mapped[str] = mapped_column(String(8), default="https")
    host: Mapped[str] = mapped_column(String(300))
    path_template: Mapped[str] = mapped_column(String(2000))
    category: Mapped[str] = mapped_column(String(80), default="general")
    auth: Mapped[list] = mapped_column(JSON, default=list)
    params: Mapped[list] = mapped_column(JSON, default=list)
    pagination: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rate_limit: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    statuses: Mapped[list] = mapped_column(JSON, default=list)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    sample_request_ids: Mapped[list] = mapped_column(JSON, default=list)
    schemas: Mapped[list["EndpointSchema"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class EndpointSchema(Entity):
    __tablename__ = "endpoint_schemas"
    endpoint_id: Mapped[int] = fk("endpoints.id")
    kind: Mapped[str] = mapped_column(String(10))  # request | response
    status: Mapped[int] = mapped_column(Integer, default=0)
    body: Mapped[dict] = mapped_column(JSON, default=dict)


class Spec(Entity):
    __tablename__ = "specs"
    project_id: Mapped[int] = fk("projects.id")
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)


class SDK(Entity):
    __tablename__ = "sdks"
    project_id: Mapped[int] = fk("projects.id")
    language: Mapped[str] = mapped_column(String(20))
    version: Mapped[str] = mapped_column(String(20), default="0.1.0")
    path: Mapped[str] = mapped_column(Text)
    operations: Mapped[list] = mapped_column(JSON, default=list)


class AISession(Entity):
    __tablename__ = "ai_sessions"
    project_id: Mapped[int] = fk("projects.id")
    title: Mapped[str] = mapped_column(String(200), default="Conversation")
    provider: Mapped[str] = mapped_column(String(20), default="builtin")
    model: Mapped[str] = mapped_column(String(100), default="")


class AIMessage(Entity):
    __tablename__ = "ai_messages"
    session_id: Mapped[int] = fk("ai_sessions.id")
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str] = mapped_column(EncryptedText)
    citations: Mapped[list] = mapped_column(JSON, default=list)


class AIUsage(Entity):
    __tablename__ = "ai_usage"
    project_id: Mapped[int] = fk("projects.id")
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100))
    purpose: Mapped[str] = mapped_column(String(40))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)


class Finding(Entity):
    __tablename__ = "findings"
    project_id: Mapped[int] = fk("projects.id")
    rule: Mapped[str] = mapped_column(String(60))
    severity: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="open")


class ChangeReport(Entity):
    __tablename__ = "change_reports"
    project_id: Mapped[int] = fk("projects.id")
    base_capture_id: Mapped[int] = mapped_column(Integer)
    head_capture_id: Mapped[int] = mapped_column(Integer)
    changes: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)


class SavedRequest(Entity):
    __tablename__ = "saved_requests"
    project_id: Mapped[int] = fk("projects.id")
    collection: Mapped[str] = mapped_column(String(100), default="Default")
    name: Mapped[str] = mapped_column(String(200))
    definition: Mapped[dict] = mapped_column(JSON)


class EnvironmentVariable(Entity):
    __tablename__ = "environment_variables"
    __table_args__ = (UniqueConstraint("project_id", "name"),)
    project_id: Mapped[int] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(100))
    value: Mapped[str] = mapped_column(EncryptedText)
    secret: Mapped[bool] = mapped_column(Boolean, default=True)


class TestExecution(Entity):
    __tablename__ = "test_executions"
    project_id: Mapped[int] = fk("projects.id")
    saved_request_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    method: Mapped[str] = mapped_column(String(10))
    url: Mapped[str] = mapped_column(Text)
    status: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[float] = mapped_column(Float, default=0)
    assertions: Mapped[list] = mapped_column(JSON, default=list)
    passed: Mapped[bool] = mapped_column(Boolean, default=True)


class Workflow(Entity):
    __tablename__ = "workflows"
    project_id: Mapped[int] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(200))
    nodes: Mapped[list] = mapped_column(JSON, default=list)
    edges: Mapped[list] = mapped_column(JSON, default=list)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=0)  # 0 = not scheduled
    last_scheduled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class WorkflowRun(Entity):
    __tablename__ = "workflow_runs"
    workflow_id: Mapped[int] = fk("workflows.id")
    status: Mapped[str] = mapped_column(String(20), default="running")
    log: Mapped[list] = mapped_column(JSON, default=list)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    pending: Mapped[list] = mapped_column(JSON, default=list)  # node ids still to run


class AuditEvent(Entity):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_created_at", "created_at"),)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80))
    detail: Mapped[str] = mapped_column(Text, default="")


class Setting(Entity):
    __tablename__ = "settings"
    __table_args__ = (UniqueConstraint("owner_id", "key"),)
    owner_id: Mapped[int] = fk("users.id")
    key: Mapped[str] = mapped_column(String(80))
    value: Mapped[str] = mapped_column(Text)
