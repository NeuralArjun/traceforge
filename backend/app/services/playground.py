"""API Playground: authorized, rate-limited requests with assertions and code export."""

import asyncio
import json
import re
import shlex
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from app.security.netguard import DESTRUCTIVE_METHODS, BlockedTarget, safe_request
from app.security.redact import MASK, is_sensitive_key, redact_url

VARIABLE = re.compile(r"\{\{\s*([A-Za-z_]\w*)\s*\}\}")
_running: dict[tuple[int, str], asyncio.Task] = {}


def substitute(text: str, variables: dict[str, str]) -> str:
    def replace(match):
        if match.group(1) not in variables:
            raise ValueError(f"Unknown environment variable: {match.group(1)}")
        return variables[match.group(1)]

    return VARIABLE.sub(replace, text)


def build(definition: dict, variables: dict[str, str]) -> tuple[str, str, dict, bytes | None]:
    method = definition["method"].upper()
    parts = urlsplit(substitute(definition["url"], variables))
    query = parse_qsl(parts.query, keep_blank_values=True)
    query += [(substitute(k, variables), substitute(v, variables)) for k, v in definition.get("query", []) if k]
    url = urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(query), ""))
    headers = {substitute(k, variables): substitute(v, variables) for k, v in definition.get("headers", []) if k}
    auth = definition.get("auth") or {}
    if auth.get("type") == "bearer" and auth.get("token"):
        headers["Authorization"] = f"Bearer {substitute(auth['token'], variables)}"
    elif auth.get("type") == "apikey" and auth.get("name"):
        headers[auth["name"]] = substitute(auth.get("token", ""), variables)
    if any("\r" in v or "\n" in v for v in headers.values()):
        raise ValueError("Header values cannot contain line breaks")
    body = None
    if definition.get("body") and method not in ("GET", "HEAD"):
        text = substitute(definition["body"], variables)
        try:
            json.loads(text)
        except ValueError as exc:
            raise ValueError(f"Body is not valid JSON: {exc}") from exc
        body = text.encode()
        headers.setdefault("Content-Type", "application/json")
    return method, url, headers, body


def _lookup(data, path: str):
    for part in filter(None, re.split(r"\.|\[|\]", path.removeprefix("$"))):
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


def evaluate(assertions: list[dict], response: dict) -> list[dict]:
    results = []
    try:
        data = json.loads(response["body"])
    except ValueError:
        data = None
    for item in assertions:
        kind, target, expected = item.get("type"), item.get("target", ""), item.get("expected", "")
        passed, message = False, ""
        try:
            if kind == "status":
                passed, message = response["status"] == int(expected), f"status is {response['status']}"
            elif kind == "max_ms":
                passed, message = response["duration_ms"] <= float(expected), f"took {response['duration_ms']} ms"
            elif kind == "header":
                actual = {k.lower(): v for k, v in response["headers"].items()}.get(target.lower(), "")
                passed, message = str(expected).lower() in actual.lower(), f"{target} is '{actual}'"
            elif kind == "json_exists":
                _lookup(data, target)
                passed, message = True, f"{target} exists"
            elif kind == "json_equals":
                actual = _lookup(data, target)
                wanted = expected
                if isinstance(expected, str) and not isinstance(actual, str):
                    wanted = json.loads(expected)
                passed, message = actual == wanted, f"{target} is {json.dumps(actual)[:80]}"
            elif kind == "schema":
                schema = json.loads(expected) if isinstance(expected, str) else expected
                Draft202012Validator.check_schema(schema)
                errors = list(Draft202012Validator(schema).iter_errors(data))[:3]
                passed, message = not errors, "; ".join(e.message[:150] for e in errors) or "matches the schema"
            else:
                message = f"unknown assertion {kind}"
        except (KeyError, IndexError, TypeError):
            message = f"{target} not found"
        except (ValueError, SchemaError) as exc:
            message = f"invalid assertion: {str(exc)[:150]}"
        results.append({"type": kind, "target": target, "passed": passed, "message": message})
    return results


async def send(definition: dict, variables: dict[str, str], secrets: set[str], domains, confirm: bool, request_key: tuple[int, str] | None = None) -> dict:
    method, url, headers, body = build(definition, variables)
    if method in DESTRUCTIVE_METHODS and not confirm:
        raise PermissionError(f"{method} can change data on the server. Approve this request explicitly.")
    task = asyncio.ensure_future(safe_request(method, url, domains, headers, body))
    if request_key:
        _running[request_key] = task
    try:
        reply = await task
    except asyncio.CancelledError:
        if request_key and request_key not in _running:  # cancelled by the user
            raise BlockedTarget("Request cancelled") from None
        raise
    except httpx.HTTPError as exc:
        raise BlockedTarget(f"Request failed: {type(exc).__name__}") from exc
    finally:
        if request_key:
            _running.pop(request_key, None)

    text = reply.text
    for secret in secrets:  # never echo stored secrets back to the browser
        if len(secret) >= 4:
            text = text.replace(secret, MASK)
    response = {
        "status": reply.status, "headers": reply.headers, "body": text, "size": len(reply.content),
        "duration_ms": reply.duration_ms, "truncated": reply.truncated, "url": redact_url(reply.url), "method": method,
    }
    response["assertions"] = evaluate(definition.get("assertions", []), response)
    response["passed"] = all(a["passed"] for a in response["assertions"])
    return response


def cancel(request_key: tuple[int, str]) -> bool:
    task = _running.pop(request_key, None)
    return bool(task and task.cancel())


def export_code(definition: dict, language: str) -> str:
    """Code for a request. Credentials become environment variable references."""
    names: list[str] = []

    def secret(name: str) -> str:
        env = re.sub(r"\W+", "_", name).upper()
        names.append(env)
        return f"__ENV_{env}__"

    placeholder = {v: secret(v) for v in VARIABLE.findall(json.dumps(definition))}
    method = definition["method"].upper()
    url = VARIABLE.sub(lambda m: placeholder[m.group(1)], definition["url"])
    query = [(k, VARIABLE.sub(lambda m: placeholder[m.group(1)], v)) for k, v in definition.get("query", []) if k]
    if query:
        url += ("&" if "?" in url else "?") + urlencode(query, safe="_")
    headers = {}
    for key, value in definition.get("headers", []):
        if key:
            value = VARIABLE.sub(lambda m: placeholder[m.group(1)], value)
            headers[key] = secret(key) if is_sensitive_key(key) and "__ENV_" not in value else value
    auth = definition.get("auth") or {}
    if auth.get("type") in ("bearer", "apikey") and auth.get("token"):
        token = VARIABLE.sub(lambda m: placeholder[m.group(1)], auth["token"])
        token = token if "__ENV_" in token else secret("API_TOKEN")
        if auth["type"] == "bearer":
            headers["Authorization"] = f"Bearer {token}"
        elif auth.get("name"):
            headers[auth["name"]] = token
    body = definition.get("body") if method not in ("GET", "HEAD") else None
    if body:
        body = VARIABLE.sub(lambda m: placeholder[m.group(1)], body)
        headers.setdefault("Content-Type", "application/json")

    if language == "curl":
        def shell(text):
            if "__ENV_" not in text:
                return shlex.quote(text)
            escaped = re.sub(r'([\\"`$])', r"\\\1", text)
            return '"' + re.sub(r"__ENV_(\w+?)__", r"${\1}", escaped) + '"'

        lines = [f"curl -X {shlex.quote(method)} {shell(url)}"]
        lines += [f"  -H {shell(f'{k}: {v}')}" for k, v in headers.items()]
        if body:
            lines.append(f"  --data {shell(body)}")
        return " \\\n".join(lines)

    def literal(text: str) -> str:
        quoted = json.dumps(text)
        if "__ENV_" not in text:
            return quoted
        if language == "python":
            return re.sub(r"__ENV_(\w+?)__", r'" + os.environ["\1"] + "', quoted)
        return re.sub(r"__ENV_(\w+?)__", r'" + process.env.\1 + "', quoted)

    header_lines = ",\n".join(f"    {json.dumps(k)}: {literal(v)}" for k, v in headers.items())
    if language == "python":
        out = ["import os", "", "import httpx", "", "response = httpx.request(", f"    {json.dumps(method)},", f"    {literal(url)},"]
        if headers:
            out.append(f"    headers={{\n{header_lines}\n    }},")
        if body:
            out.append(f"    content={literal(body)},")
        out += ["    timeout=30,", ")", "response.raise_for_status()", "print(response.text)"]
        return "\n".join(out)
    if language in ("javascript", "typescript"):
        options = [f"  method: {json.dumps(method)},"]
        if headers:
            options.append(f"  headers: {{\n{header_lines}\n  }},")
        if body:
            options.append(f"  body: {literal(body)},")
        annotation = ": Response" if language == "typescript" else ""
        return (f"const response{annotation} = await fetch({literal(url)}, {{\n" + "\n".join(options) +
                "\n});\nif (!response.ok) throw new Error(`HTTP ${response.status}`);\nconsole.log(await response.text());")
    raise ValueError("Export is available for curl, python, javascript and typescript")
