"""Browser Studio, captures, Network Inspector and endpoint discovery."""

import asyncio
import base64
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Response, WebSocket, WebSocketDisconnect
from sqlalchemy import String, cast, delete, func, or_, select

from app.ai import engineer
from app.api.deps import COOKIE, DB, CurrentUser, OwnedProject, audit, owned, project_domains, user_settings
from app.browser.manager import Session, browser_manager
from app.core.config import get_settings
from app.core.security import read_token
from app.database.db import session_scope
from app.engines.har import parse_har, to_har
from app.models import models as m
from app.schemas.schemas import BrowserInput, BrowserStart, HarImport, StepApproval, StepRequest
from app.security.netguard import require_authorized, safe_request
from app.security.redact import redact_url
from app.services.capture import endpoint_dict, project_endpoints, rebuild_inventory, store_exchange

router = APIRouter()


def _live(db, session_id: int, user) -> Session:
    owned(db, m.BrowserSession, session_id, user)
    try:
        return browser_manager.get(session_id)
    except KeyError as exc:
        raise HTTPException(409, "This browser session is closed") from exc


@router.post("/api/projects/{project_id}/browser/check", tags=["browser"])
async def compatibility(data: BrowserStart, project: OwnedProject, db: DB):
    """One GET to see whether the site is reachable and what it needs."""
    domains = project_domains(db, project.id)
    require_authorized(data.url, domains)
    try:
        reply = await safe_request("GET", data.url, domains, max_bytes=200_000, timeout=20)
    except httpx.HTTPError as exc:
        return {"reachable": False, "notes": [f"{type(exc).__name__}: the site could not be reached"]}
    body = reply.text.lower()
    notes = []
    if reply.status in (401, 403):
        notes.append("The page needs sign-in. Sign in yourself inside the browser.")
    if any(t in body for t in ("g-recaptcha", "h-captcha", "cf-challenge")):
        notes.append("A CAPTCHA is present. TraceForge will not solve it; complete it yourself.")
    if "serviceworker.register" in body:
        notes.append("Service workers are blocked during capture, so offline features may differ.")
    if data.url.startswith("http://"):
        notes.append("The site uses unencrypted HTTP.")
    return {"reachable": True, "status": reply.status, "content_type": reply.headers.get("content-type", ""), "notes": notes}


@router.post("/api/projects/{project_id}/browser", tags=["browser"], status_code=201)
async def start_browser(data: BrowserStart, project: OwnedProject, user: CurrentUser, db: DB):
    domains = project_domains(db, project.id)
    require_authorized(data.url, domains)
    record = m.BrowserSession(project_id=project.id, start_url=redact_url(data.url), objective=data.objective)
    db.add(record)
    db.flush()
    capture = m.CaptureSession(project_id=project.id, browser_session_id=record.id,
                               name=data.name or f"{urlsplit(data.url).hostname} · {record.created_at:%d %b %H:%M}")
    db.add(capture)
    audit(db, user.id, "browser.start", project.id, redact_url(data.url))
    db.commit()
    session = Session(record.id, project.id, capture.id, domains, data.allow_writes)
    try:
        await browser_manager.open(session, data.url)
    except Exception:
        record.status, record.closed_at = "failed", m.utcnow()
        db.commit()
        raise
    return {"id": record.id, "capture_id": capture.id}


@router.get("/api/projects/{project_id}/browser", tags=["browser"])
def list_sessions(project: OwnedProject, db: DB):
    rows = db.scalars(select(m.BrowserSession).where(m.BrowserSession.project_id == project.id)
                      .order_by(m.BrowserSession.id.desc()).limit(30))
    result = []
    for row in rows:
        live = browser_manager.sessions.get(row.id)
        status = "active" if live else ("closed" if row.status == "active" else row.status)
        capture_id = db.scalar(select(m.CaptureSession.id).where(m.CaptureSession.browser_session_id == row.id))
        result.append({**row.as_dict(), "status": status, "capture_id": capture_id})
    return result


@router.get("/api/browser/{session_id}", tags=["browser"])
def session_state(session_id: int, user: CurrentUser, db: DB):
    session = _live(db, session_id, user)
    return {"id": session.id, "capture_id": session.capture_id, "url": redact_url(session.page.url), "captured": session.count,
            "history": session.history[-50:], "diagnostics": session.diagnostics, "allow_writes": session.allow_writes}


@router.post("/api/browser/{session_id}/input", tags=["browser"])
async def browser_input(session_id: int, data: BrowserInput, user: CurrentUser, db: DB):
    await browser_manager.input(_live(db, session_id, user), data.model_dump())
    return {"ok": True}


@router.get("/api/browser/{session_id}/screenshot", tags=["browser"])
async def screenshot(session_id: int, user: CurrentUser, db: DB):
    data = await browser_manager.screenshot(_live(db, session_id, user))
    return Response(base64.b64decode(data), media_type="image/jpeg",
                    headers={"Content-Disposition": f'attachment; filename="session-{session_id}.jpg"'})


@router.post("/api/browser/{session_id}/propose", tags=["browser"])
async def propose(session_id: int, data: StepRequest, user: CurrentUser, db: DB):
    session = _live(db, session_id, user)
    snapshot = await browser_manager.snapshot(session)
    step = await engineer.propose_step(db, session.project_id, data.objective, snapshot,
                                       [h["url"] for h in session.history], data.provider, data.model,
                                       user_settings(db, user.id)["local_only"])
    db.commit()
    element = next((e for e in snapshot["elements"] if e["index"] == step.get("index")), None)
    return {"step": step, "element": element}


@router.post("/api/browser/{session_id}/execute", tags=["browser"])
async def execute(session_id: int, data: StepApproval, user: CurrentUser, db: DB):
    session = _live(db, session_id, user)
    audit(db, user.id, "browser.ai_step", session.project_id, f"{data.action} {data.url or data.index}")
    db.commit()
    await browser_manager.perform(session, data.model_dump())
    return {"ok": True}


@router.delete("/api/browser/{session_id}", tags=["browser"])
async def stop_browser(session_id: int, user: CurrentUser, db: DB):
    record = owned(db, m.BrowserSession, session_id, user)
    await browser_manager.close(session_id)
    if record.status == "active":
        db.refresh(record)
    audit(db, user.id, "browser.stop", record.project_id)
    db.commit()
    return {"ok": True}


@router.websocket("/ws/browser/{session_id}")
async def browser_socket(socket: WebSocket, session_id: int):
    """Live screen frames and capture events. Same-origin only, authenticated by cookie or token."""
    origin = socket.headers.get("origin")
    if origin and urlsplit(origin).netloc != socket.headers.get("host") and origin not in get_settings().cors_origins.split(","):
        return await socket.close(4403)
    user_id = read_token(socket.cookies.get(COOKIE) or socket.query_params.get("token", ""))
    with session_scope() as db:
        record = db.get(m.BrowserSession, session_id)
        project = db.get(m.Project, record.project_id) if record else None
        allowed = bool(user_id and project and project.owner_id == user_id)
    session = browser_manager.sessions.get(session_id)
    if not allowed or session is None:
        return await socket.close(4404)
    await socket.accept()
    queue: asyncio.Queue = asyncio.Queue(maxsize=60)
    session.subscribers.add(queue)
    try:
        await socket.send_json({"type": "frame", "data": await browser_manager.screenshot(session)})
        await socket.send_json({"type": "url", "url": redact_url(session.page.url)})

        async def push():
            while True:
                message = await queue.get()
                await socket.send_json(message)
                if message["type"] == "closed":
                    return

        async def pull():
            while True:
                data = BrowserInput.model_validate(await socket.receive_json())
                await browser_manager.input(session, data.model_dump())

        done, pending = await asyncio.wait({asyncio.create_task(push()), asyncio.create_task(pull())},
                                           return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in done:
            task.exception()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        session.subscribers.discard(queue)


@router.get("/api/projects/{project_id}/captures", tags=["capture"])
def list_captures(project: OwnedProject, db: DB):
    rows = db.execute(
        select(m.CaptureSession, func.count(m.Request.id)).outerjoin(m.Request)
        .where(m.CaptureSession.project_id == project.id).group_by(m.CaptureSession.id).order_by(m.CaptureSession.id.desc()))
    return [{**capture.as_dict(), "requests": count} for capture, count in rows]


@router.delete("/api/captures/{capture_id}", tags=["capture"], status_code=204)
def delete_capture(capture_id: int, user: CurrentUser, db: DB):
    capture = owned(db, m.CaptureSession, capture_id, user)
    project_id = capture.project_id
    db.execute(delete(m.CaptureSession).where(m.CaptureSession.id == capture_id))
    db.expire_all()
    rebuild_inventory(db, project_id)
    audit(db, user.id, "capture.delete", project_id, str(capture_id))
    db.commit()


@router.post("/api/projects/{project_id}/captures/har", tags=["capture"], status_code=201)
def import_har(data: HarImport, project: OwnedProject, user: CurrentUser, db: DB):
    exchanges = parse_har(data.har)
    capture = m.CaptureSession(project_id=project.id, name=data.name, source="har")
    db.add(capture)
    db.flush()
    for exchange in exchanges:
        store_exchange(db, capture.id, exchange)
    endpoints = rebuild_inventory(db, project.id)
    audit(db, user.id, "capture.import", project.id, f"{len(exchanges)} exchanges")
    db.commit()
    return {"id": capture.id, "requests": len(exchanges), "endpoints": len(endpoints)}


def _row(request: m.Request, duplicates: dict) -> dict:
    response = request.response
    return {
        "id": request.id, "capture_id": request.capture_id, "method": request.method, "url": request.url,
        "host": request.host, "path": request.path, "resource_type": request.resource_type,
        "status": response.status if response else 0, "duration_ms": response.duration_ms if response else 0,
        "size": response.size if response else 0, "content_type": response.content_type if response else "",
        "failure": response.failure if response else "", "initiator": request.initiator,
        "started_at": request.started_at.isoformat() + "Z",
        "duplicates": duplicates.get((request.method, request.url), 1),
    }


@router.get("/api/projects/{project_id}/requests", tags=["traffic"])
def list_requests(project: OwnedProject, db: DB, capture_id: int | None = None, q: str = "", method: str = "",
                  status: str = "", resource_type: str = "", sort: str = "id", order: str = "asc",
                  offset: int = 0, limit: int = 200):
    query = (select(m.Request).join(m.CaptureSession, m.Request.capture_id == m.CaptureSession.id)
             .join(m.Response, m.Response.request_id == m.Request.id).where(m.CaptureSession.project_id == project.id))
    if capture_id:
        query = query.where(m.Request.capture_id == capture_id)
    if q:
        like = f"%{q}%"
        query = query.where(or_(m.Request.url.ilike(like), cast(m.Request.headers, String).ilike(like)))
    if method:
        query = query.where(m.Request.method == method.upper())
    if resource_type:
        query = query.where(m.Request.resource_type == resource_type)
    if status == "failed":
        query = query.where(or_(m.Response.status == 0, m.Response.status >= 400))
    elif status[:1].isdigit():
        low = int(status[0]) * 100
        query = query.where(m.Response.status >= low, m.Response.status < low + 100)
    total = db.scalar(select(func.count()).select_from(query.with_only_columns(m.Request.id).subquery()))
    column = {"id": m.Request.id, "status": m.Response.status, "duration": m.Response.duration_ms,
              "size": m.Response.size, "url": m.Request.url, "method": m.Request.method}.get(sort, m.Request.id)
    query = query.order_by(column.desc() if order == "desc" else column.asc(), m.Request.id)
    rows = list(db.scalars(query.offset(max(offset, 0)).limit(min(max(limit, 1), 1000))).unique())
    repeated = db.execute(
        select(m.Request.method, m.Request.url, func.count()).join(m.CaptureSession)
        .where(m.CaptureSession.project_id == project.id, m.Request.url.in_([r.url for r in rows]))
        .group_by(m.Request.method, m.Request.url).having(func.count() > 1))
    duplicates = {(a, b): c for a, b, c in repeated}
    return {"total": total, "offset": offset, "items": [_row(r, duplicates) for r in rows]}


def _request_detail(db, request_id: int, user) -> m.Request:
    request = db.get(m.Request, request_id)
    if request is None:
        raise HTTPException(404, "Request not found")
    owned(db, m.CaptureSession, request.capture_id, user)
    return request


@router.get("/api/requests/{request_id}", tags=["traffic"])
def request_detail(request_id: int, user: CurrentUser, db: DB):
    request = _request_detail(db, request_id, user)
    response = request.response
    return {
        **_row(request, {}), "query": request.query, "request_headers": request.headers, "request_body": request.body,
        "response_headers": response.headers if response else {}, "response_body": response.body if response else None,
    }


@router.get("/api/projects/{project_id}/har", tags=["traffic"])
def export_har(project: OwnedProject, user: CurrentUser, db: DB, capture_id: int | None = None, ids: str = ""):
    query = (select(m.Request).join(m.CaptureSession).where(m.CaptureSession.project_id == project.id)
             .order_by(m.Request.id).limit(10000))
    if capture_id:
        query = query.where(m.Request.capture_id == capture_id)
    if ids:
        query = query.where(m.Request.id.in_([int(i) for i in ids.split(",") if i.isdigit()]))
    audit(db, user.id, "traffic.export_har", project.id)
    db.commit()
    import json

    return Response(json.dumps(to_har(db.scalars(query).unique()), indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="traceforge-{project.id}.har"'})


@router.get("/api/projects/{project_id}/endpoints", tags=["discovery"])
def endpoints(project: OwnedProject, db: DB):
    return project_endpoints(db, project.id)


@router.post("/api/projects/{project_id}/endpoints/rebuild", tags=["discovery"])
def rebuild(project: OwnedProject, db: DB):
    result = rebuild_inventory(db, project.id)
    db.commit()
    return {"endpoints": len(result)}


@router.get("/api/endpoints/{endpoint_id}", tags=["discovery"])
def endpoint_detail(endpoint_id: int, user: CurrentUser, db: DB):
    endpoint = owned(db, m.Endpoint, endpoint_id, user)
    return {**endpoint_dict(endpoint), "explanation": engineer.explain_endpoint(endpoint_dict(endpoint))}
