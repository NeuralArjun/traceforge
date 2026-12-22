"""Persist exchanges (redacting first) and rebuild the endpoint inventory."""

from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.engines.extract import extract
from app.models.models import CaptureSession, Endpoint, EndpointSchema, Request, Response
from app.security.redact import redact_body, redact_headers, redact_pairs, redact_url

TEXTUAL = ("json", "text", "xml", "javascript", "x-www-form-urlencoded", "graphql")


def _clip(text: str | None) -> str | None:
    if text is None:
        return None
    limit = get_settings().max_body_bytes
    return text if len(text) <= limit else text[:limit] + "\n[truncated]"


def _cookie_header(value: str) -> str:
    """Keep cookie names and security flags, never values."""
    cookies = []
    for line in value.split("\n"):
        first, _, attributes = line.partition(";")
        cookies.append(f"{first.split('=', 1)[0]}=[REDACTED]" + (f";{attributes}" if attributes else ""))
    return "\n".join(cookies)


def redact_response_headers(headers: dict) -> dict:
    result = redact_headers(headers)
    if "set-cookie" in headers:
        result["set-cookie"] = _cookie_header(headers["set-cookie"])
    return result


def _parse_time(value) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed


def store_exchange(db: Session, capture_id: int, exchange: dict) -> Request:
    """The single entry point for captured data: everything is redacted here."""
    url = redact_url(exchange["url"])
    parts = urlsplit(url)
    headers = {k.lower(): v for k, v in (exchange.get("headers") or {}).items()}
    resp_headers = {k.lower(): v for k, v in (exchange.get("resp_headers") or {}).items()}
    content_type = (exchange.get("resp_content_type") or resp_headers.get("content-type", "")).lower()
    textual = not content_type or any(t in content_type for t in TEXTUAL)
    request = Request(
        capture_id=capture_id,
        method=exchange["method"].upper(),
        url=url,
        scheme=parts.scheme,
        host=parts.netloc.lower(),
        path=parts.path[:2000] or "/",
        query=redact_pairs(exchange.get("query") or parse_qsl(urlsplit(exchange["url"]).query, keep_blank_values=True)),
        headers=redact_headers(headers),
        body=_clip(redact_body(exchange.get("body"), headers.get("content-type", ""))),
        resource_type=exchange.get("resource_type", "other")[:30],
        initiator=redact_url(exchange["initiator"]) if "://" in exchange.get("initiator", "") else exchange.get("initiator", ""),
    )
    if started := _parse_time(exchange.get("started_at")):
        request.started_at = started
    body = exchange.get("resp_body") if textual else None
    request.response = Response(
        status=exchange.get("status", 0),
        headers=redact_response_headers(resp_headers),
        body=_clip(redact_body(body, content_type)),
        content_type=content_type[:200],
        size=exchange.get("size") or len(exchange.get("resp_body") or ""),
        duration_ms=max(0.0, exchange.get("duration_ms") or 0.0),
        failure=exchange.get("failure", "")[:500],
    )
    db.add(request)
    db.flush()
    return request


def to_row(request: Request) -> dict:
    response = request.response
    return {
        "id": request.id, "method": request.method, "scheme": request.scheme, "host": request.host,
        "path": request.path, "query": request.query, "headers": request.headers, "body": request.body,
        "resource_type": request.resource_type, "status": response.status if response else 0,
        "resp_headers": response.headers if response else {}, "resp_body": response.body if response else None,
        "resp_content_type": response.content_type if response else "",
    }


def capture_rows(db: Session, capture_ids: list[int]) -> list[dict]:
    query = select(Request).where(Request.capture_id.in_(capture_ids)).order_by(Request.id)
    return [to_row(r) for r in db.scalars(query).unique()]


def rebuild_inventory(db: Session, project_id: int) -> list[Endpoint]:
    """Recompute endpoints from all captures of a project, keeping ids stable."""
    ids = list(db.scalars(select(CaptureSession.id).where(CaptureSession.project_id == project_id)))
    existing = {
        (e.method, e.host, e.path_template): e
        for e in db.scalars(select(Endpoint).where(Endpoint.project_id == project_id))
    }
    result = []
    for item in extract(capture_rows(db, ids)):
        item.pop("succeeded")
        request_schema = item.pop("request_schema")
        response_schemas = item.pop("response_schemas")
        key = (item["method"], item["host"], item["path_template"])
        endpoint = existing.pop(key, None)
        if endpoint is None:
            endpoint = Endpoint(project_id=project_id)
            db.add(endpoint)
        for name, value in item.items():
            setattr(endpoint, name, value)
        schemas = [EndpointSchema(kind="request", body=request_schema)] if request_schema else []
        schemas += [EndpointSchema(kind="response", status=s, body=b) for s, b in sorted(response_schemas.items())]
        endpoint.schemas = schemas
        result.append(endpoint)
    for stale in existing.values():
        db.delete(stale)
    db.flush()
    return result


def endpoint_dict(endpoint: Endpoint) -> dict:
    data = endpoint.as_dict()
    data["request_schema"] = next((s.body for s in endpoint.schemas if s.kind == "request"), None)
    data["response_schemas"] = {str(s.status): s.body for s in endpoint.schemas if s.kind == "response"}
    return data


def project_endpoints(db: Session, project_id: int) -> list[dict]:
    query = select(Endpoint).where(Endpoint.project_id == project_id).order_by(Endpoint.host, Endpoint.path_template, Endpoint.method)
    return [endpoint_dict(e) for e in db.scalars(query)]
