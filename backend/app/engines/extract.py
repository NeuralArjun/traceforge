"""Turn captured exchanges into an endpoint inventory with inferred schemas.

Pure functions over plain dicts ("rows") so the same logic serves persistence and change detection.
A row has: id, method, scheme, host, path, query [[name, value]], headers, body, resource_type,
status, resp_headers, resp_body, resp_content_type.
"""

import json
import re
from collections import Counter

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
HEX_ID = re.compile(r"^(?=.*\d)[0-9a-f]{16,}$", re.I)
STATIC = re.compile(r"\.(js|mjs|css|png|jpe?g|gif|svg|ico|woff2?|ttf|map|webp|mp4|html?)$", re.I)
PAGE_PARAMS = {
    "cursor": "cursor", "after": "cursor", "before": "cursor", "page_token": "cursor", "next_token": "cursor",
    "offset": "offset", "skip": "offset", "page": "page", "per_page": "page", "page_size": "page",
}
NEXT_FIELDS = ("next_cursor", "nextCursor", "next_page_token", "nextPageToken", "next", "next_page", "has_more", "hasMore", "total_pages")
FORMATS = (
    ("date-time", re.compile(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:?\d\d)?$")),
    ("date", re.compile(r"^\d{4}-\d\d-\d\d$")),
    ("uuid", UUID),
    ("email", re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")),
    ("uri", re.compile(r"^https?://\S+$")),
)


def singular(word: str) -> str:
    word = re.sub(r"\W+", "_", word).strip("_").lower() or "item"
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ses", "xes")):
        return word[:-2]
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def normalize_path(path: str) -> tuple[str, list[dict]]:
    """/users/7/orders/9f..  ->  /users/{user_id}/orders/{order_id}"""
    segments, params, previous, used = [], [], "item", Counter()
    for segment in path.split("/"):
        kind = None
        if segment.isdigit():
            kind = {"type": "integer"}
        elif UUID.match(segment):
            kind = {"type": "string", "format": "uuid"}
        elif HEX_ID.match(segment):
            kind = {"type": "string"}
        if kind:
            base = f"{singular(previous)}_id"
            used[base] += 1
            name = base if used[base] == 1 else f"{base}_{used[base]}"
            segments.append("{" + name + "}")
            params.append({"name": name, "in": "path", "required": True, "schema": kind, "example": segment})
        else:
            segments.append(segment)
            previous = segment or previous
    return "/".join(segments) or "/", params


def infer(value) -> dict:
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, int):
        return {"type": "integer"}
    if isinstance(value, float):
        return {"type": "number"}
    if isinstance(value, str):
        for name, pattern in FORMATS:
            if pattern.match(value):
                return {"type": "string", "format": name}
        return {"type": "string"}
    if isinstance(value, list):
        items = None
        for item in value[:200]:
            items = merge(items, infer(item))
        return {"type": "array", "items": items or {}}
    return {"type": "object", "properties": {k: infer(v) for k, v in value.items()}, "required": sorted(value)}


def _types(schema: dict) -> list[str]:
    kind = schema.get("type", [])
    return kind if isinstance(kind, list) else [kind]


def merge(a: dict | None, b: dict) -> dict:
    """Combine two observed schemas: union of types, required = present in every sample."""
    if a is None:
        return b
    if not a:
        return b
    types = list(dict.fromkeys(_types(a) + _types(b)))
    if "number" in types and "integer" in types:
        types.remove("integer")
    result: dict = {"type": types[0] if len(types) == 1 else types}
    if "object" in types:
        left, right = a.get("properties"), b.get("properties")
        if left is None or right is None:
            source = a if left is not None else b
            result["properties"] = source.get("properties", {})
            result["required"] = source.get("required", [])
        else:
            result["properties"] = {
                key: merge(left.get(key), right[key]) if key in right else left[key] for key in {**left, **right}
            }
            result["required"] = sorted(set(a.get("required", [])) & set(b.get("required", [])))
    if "array" in types:
        items = [s["items"] for s in (a, b) if s.get("items")]
        result["items"] = items[0] if len(items) == 1 else merge(items[0], items[1]) if items else {}
    formats = {s.get("format") for s in (a, b) if "string" in _types(s)}
    if len(formats) == 1 and (fmt := formats.pop()):
        result["format"] = fmt
    return result


def parse_json(text: str | None):
    if not text or text.lstrip()[:1] not in "{[":
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def is_api_call(row: dict) -> bool:
    if row.get("resource_type") in ("websocket", "document", "stylesheet", "script", "image", "font", "media"):
        return False
    if STATIC.search(row["path"]) or row["method"] == "OPTIONS" and row.get("resource_type") == "preflight":
        return False
    content_type = (row.get("resp_content_type") or "").lower()
    if "html" in content_type and row.get("status", 0) < 400:
        return False
    return (
        row.get("resource_type") in ("xhr", "fetch", "playground")
        or "json" in content_type
        or "xml" in content_type
        or re.search(r"/(api|graphql|rest|v\d+)(/|$)", row["path"]) is not None
    )


def auth_of(row: dict) -> set[str]:
    headers = row.get("headers") or {}
    found = set()
    authorization = headers.get("authorization", "").lower()
    if authorization.startswith("bearer"):
        found.add("bearer")
    elif authorization.startswith("basic"):
        found.add("basic")
    elif authorization:
        found.add("apiKey:header:authorization")
    for name in headers:
        if name in ("x-api-key", "api-key", "x-auth-token", "x-goog-api-key"):
            found.add(f"apiKey:header:{name}")
    for name, _ in row.get("query") or []:
        if name.lower() in ("api_key", "apikey", "access_token", "key"):
            found.add(f"apiKey:query:{name}")
    if "cookie" in headers:
        found.add("cookie")
    return found


def rate_limit_of(row: dict) -> dict:
    wanted = ("x-ratelimit-", "ratelimit-", "x-rate-limit-", "retry-after", "ratelimit")
    found = {k: v for k, v in (row.get("resp_headers") or {}).items() if k.startswith(wanted)}
    if row.get("status") == 429:
        found["observed-429"] = "true"
    return found


def _category(template: str) -> str:
    for segment in template.split("/"):
        if segment and not segment.startswith("{") and not re.fullmatch(r"api|rest|v\d+", segment, re.I):
            return segment.lower()[:80]
    return "general"


def _scalar_schema(values: list[str]) -> dict:
    if all(re.fullmatch(r"-?\d+", v) for v in values):
        return {"type": "integer"}
    if all(v.lower() in ("true", "false") for v in values):
        return {"type": "boolean"}
    return {"type": "string"}


def extract(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, dict] = {}
    for row in rows:
        if not is_api_call(row):
            continue
        template, path_params = normalize_path(row["path"])
        key = (row["method"], row["host"], template)
        group = groups.setdefault(key, {"rows": [], "path_params": path_params, "scheme": row.get("scheme", "https")})
        group["rows"].append(row)

    endpoints = []
    for (method, host, template), group in sorted(groups.items(), key=lambda i: (i[0][1], i[0][2], i[0][0])):
        samples = group["rows"]
        succeeded = [r for r in samples if 200 <= r.get("status", 0) < 400]
        auth, rate, headers_seen, csrf = set(), {}, set(), False
        query_values: dict[str, list[str]] = {}
        query_counts: Counter = Counter()
        request_schema, responses, pagination = None, {}, {}
        for row in samples:
            auth |= auth_of(row)
            rate |= rate_limit_of(row)
            for name in row.get("headers") or {}:
                if "csrf" in name or "xsrf" in name:
                    csrf = True
                elif name.startswith("x-") and name not in ("x-api-key", "x-auth-token"):
                    headers_seen.add(name)
            for name, value in row.get("query") or []:
                query_values.setdefault(name, []).append(value)
            query_counts.update({name for name, _ in row.get("query") or []})
            if (payload := parse_json(row.get("body"))) is not None and row.get("status", 0) < 400:
                request_schema = merge(request_schema, infer(payload))
            if (payload := parse_json(row.get("resp_body"))) is not None:
                status = row.get("status", 0)
                responses[status] = merge(responses.get(status), infer(payload))
                if isinstance(payload, dict):
                    for field in NEXT_FIELDS:
                        if field in payload:
                            pagination.setdefault("response_fields", set()).add(field)
            if 'rel="next"' in (row.get("resp_headers") or {}).get("link", ""):
                pagination["style"] = "link"

        params = list(group["path_params"])
        for name, values in query_values.items():
            params.append({
                "name": name, "in": "query", "required": query_counts[name] == len(samples),
                "schema": _scalar_schema(values), "example": values[0][:80],
            })
            if style := PAGE_PARAMS.get(name.lower()):
                pagination.setdefault("style", style)
                pagination.setdefault("params", set()).add(name)
        params += [{"name": n, "in": "header", "required": False, "schema": {"type": "string"}} for n in sorted(headers_seen)]
        if pagination:
            pagination = {k: sorted(v) if isinstance(v, set) else v for k, v in pagination.items()}
            pagination.setdefault("style", "cursor" if pagination.get("response_fields") else "page")
        if csrf:
            auth.add("csrf-token")
        if not auth and any(r.get("status") in (401, 403) for r in samples):
            auth.add("required-unknown")

        endpoints.append({
            "method": method, "host": host, "path_template": template, "scheme": group["scheme"],
            "category": _category(template), "auth": sorted(auth), "params": params,
            "pagination": pagination or None, "rate_limit": rate or None,
            "statuses": sorted({r.get("status", 0) for r in samples}),
            "hits": len(samples), "succeeded": len(succeeded),
            "sample_request_ids": [r["id"] for r in samples[-5:]],
            "request_schema": request_schema, "response_schemas": responses,
        })
    return endpoints
