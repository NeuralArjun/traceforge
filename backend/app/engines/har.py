"""HAR 1.2 import and export."""

from urllib.parse import parse_qsl, urlsplit


def _headers(items: dict) -> list[dict]:
    return [{"name": k, "value": v} for k, v in (items or {}).items()]


def to_har(requests) -> dict:
    """`requests` are Request rows (already redacted at ingestion)."""
    entries = []
    for request in requests:
        response = request.response
        entry = {
            "startedDateTime": request.started_at.isoformat() + "Z",
            "time": response.duration_ms if response else 0,
            "request": {
                "method": request.method, "url": request.url, "httpVersion": "HTTP/1.1",
                "headers": _headers(request.headers), "cookies": [], "headersSize": -1,
                "queryString": [{"name": k, "value": v} for k, v in request.query or []],
                "bodySize": len(request.body or ""),
            },
            "response": {
                "status": response.status if response else 0, "statusText": "", "httpVersion": "HTTP/1.1",
                "headers": _headers(response.headers if response else {}), "cookies": [], "redirectURL": "",
                "headersSize": -1, "bodySize": response.size if response else 0,
                "content": {
                    "size": response.size if response else 0,
                    "mimeType": response.content_type if response else "",
                    "text": (response.body if response else "") or "",
                },
            },
            "cache": {}, "timings": {"send": 0, "wait": response.duration_ms if response else 0, "receive": 0},
            "_resourceType": request.resource_type, "_initiator": request.initiator,
        }
        if request.body:
            entry["request"]["postData"] = {"mimeType": (request.headers or {}).get("content-type", ""), "text": request.body}
        entries.append(entry)
    return {"log": {"version": "1.2", "creator": {"name": "TraceForge", "version": "1.0.0"}, "entries": entries}}


def parse_har(data: dict) -> list[dict]:
    """Return raw exchange dicts; the capture service redacts them before storing."""
    try:
        entries = data["log"]["entries"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Not a HAR file: log.entries is missing") from exc
    exchanges = []
    for entry in entries[:5000]:
        try:
            request, response = entry["request"], entry.get("response") or {}
            url = request["url"]
            if urlsplit(url).scheme not in ("http", "https"):
                continue
            content = response.get("content") or {}
            text = content.get("text") if content.get("encoding") != "base64" else None
            exchanges.append({
                "method": str(request["method"]).upper()[:10], "url": url,
                "query": parse_qsl(urlsplit(url).query, keep_blank_values=True),
                "headers": {h["name"].lower(): h["value"] for h in request.get("headers", [])},
                "body": (request.get("postData") or {}).get("text"),
                "resource_type": entry.get("_resourceType", "fetch"), "initiator": str(entry.get("_initiator", "")),
                "status": int(response.get("status", 0)),
                "resp_headers": {h["name"].lower(): h["value"] for h in response.get("headers", [])},
                "resp_body": text, "resp_content_type": content.get("mimeType", ""),
                "size": int(content.get("size", 0) or 0), "duration_ms": float(entry.get("time", 0) or 0),
                "started_at": entry.get("startedDateTime"),
            })
        except (KeyError, TypeError, ValueError):
            continue
    return exchanges
