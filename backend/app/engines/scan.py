"""Security checks over captured traffic, source code and dependency manifests."""

import json
import re

import httpx

from app.core.config import get_settings
from app.security.redact import MASK, VALUE_PATTERNS

SEVERITIES = ("critical", "high", "medium", "low", "info")
LOCAL = ("localhost", "127.0.0.1", "[::1]")

CODE_RULES = [
    ("unsafe-deserialization", "high", "Unsafe deserialization", re.compile(r"\b(pickle\.loads?|marshal\.loads?|yaml\.load\((?![^)]*SafeLoader)|unserialize\(|BinaryFormatter|ObjectInputStream)")),
    ("dynamic-code", "high", "Dynamic code execution", re.compile(r"(?<![\w.])(eval|exec)\(|new Function\(|Invoke-Expression")),
    ("tls-disabled", "high", "TLS verification disabled", re.compile(r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false|InsecureSkipVerify\s*:\s*true|CURLOPT_SSL_VERIFYPEER\s*,\s*(false|0)|VERIFY_NONE")),
    ("shell-injection", "high", "Command run through a shell", re.compile(r"shell\s*=\s*True|os\.system\(")),
    ("insecure-http", "medium", "Plain HTTP URL", re.compile(r"""["']http://(?!localhost|127\.0\.0\.1|\[::1\]|www\.w3\.org|maven\.apache\.org|schemas\.)[\w.-]+""")),
    ("hardcoded-secret", "critical", "Hardcoded credential", re.compile(r"""(?i)(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*["'](?!\[|\$|\{|test|sample|example|changeme|<)[^"'\s]{8,}["']""")),
]


def _finding(rule, severity, title, detail, evidence):
    return {"rule": rule, "severity": severity, "title": title, "detail": detail, "evidence": evidence}


def scan_traffic(requests) -> list[dict]:
    """`requests` are stored Request rows. Findings are de-duplicated per rule and endpoint."""
    found: dict[tuple, dict] = {}

    def add(request, rule, severity, title, detail):
        key = (rule, request.host, request.path)
        found.setdefault(key, _finding(rule, severity, f"{title}: {request.method} {request.path}", detail, f"R{request.id}"))

    for request in requests:
        response = request.response
        headers = response.headers if response else {}
        hostname = request.host.rsplit(":", 1)[0]
        local = hostname in LOCAL
        if request.scheme in ("http", "ws") and not local:
            add(request, "insecure-transport", "high", "Unencrypted transport", "Traffic can be read or changed in transit. Use HTTPS.")
        if any(MASK in v for _, v in request.query or []):
            add(request, "secret-in-url", "high", "Secret sent in the URL", "URLs end up in logs and history. Send credentials in a header.")
        if request.headers.get("authorization", "").startswith("Basic"):
            add(request, "basic-auth", "medium", "HTTP Basic authentication", "Basic sends the password on every call. Prefer short-lived tokens.")
        if not response or not response.status:
            continue
        origin = headers.get("access-control-allow-origin")
        if origin == "*" and headers.get("access-control-allow-credentials") == "true":
            add(request, "cors-wildcard-credentials", "high", "Permissive CORS", "Wildcard origin together with credentials.")
        elif origin == "*" and ("authorization" in request.headers or "cookie" in request.headers):
            add(request, "cors-wildcard", "medium", "Wildcard CORS on authenticated data", "Restrict Access-Control-Allow-Origin.")
        for cookie in headers.get("set-cookie", "").split("\n"):
            if not cookie:
                continue
            lower = cookie.lower()
            missing = [flag for flag, token in (("HttpOnly", "httponly"), ("Secure", "secure"), ("SameSite", "samesite"))
                       if token not in lower and not (token == "secure" and local)]
            if missing:
                add(request, "cookie-flags", "medium", "Cookie without protective flags", f"{cookie.split('=')[0]} lacks {', '.join(missing)}.")
        body = response.body or ""
        if response.status >= 500 and re.search(r"Traceback \(most recent call last\)|\bat [\w.$]+\([\w.]+:\d+\)|SQLSTATE|stack trace", body, re.I):
            add(request, "verbose-error", "medium", "Stack trace in error response", "Internal details are exposed to clients.")
        if re.search(r"/\d+(\.\d+){1,2}", headers.get("server", "")) or headers.get("x-powered-by"):
            add(request, "version-disclosure", "low", "Server software disclosed", f"{headers.get('server') or headers.get('x-powered-by')}")
        if request.scheme == "https" and "strict-transport-security" not in headers:
            found.setdefault(("hsts", request.host), _finding("hsts", "low", f"No HSTS header on {request.host}", "Add Strict-Transport-Security.", f"R{request.id}"))
        if "json" in response.content_type and headers.get("x-content-type-options") != "nosniff":
            found.setdefault(("nosniff", request.host), _finding("nosniff", "info", f"No X-Content-Type-Options on {request.host}", "Add `nosniff`.", f"R{request.id}"))
        if request.headers.get("authorization") is None and request.headers.get("cookie") is None and MASK in body and response.status == 200:
            add(request, "secret-in-response", "high", "Credential returned without authentication", "An anonymous response contains a secret-looking value.")
    return list(found.values())


def scan_code(files: dict[str, str]) -> list[dict]:
    findings = []
    for name, content in files.items():
        for number, line in enumerate(content.splitlines(), 1):
            for rule, severity, title, pattern in CODE_RULES:
                if pattern.search(line):
                    findings.append(_finding(rule, severity, f"{title} in {name}", "Review this line.", f"{name}:{number}"))
            for kind, pattern in VALUE_PATTERNS:
                if kind not in ("bearer_token", "basic_auth", "url_credentials") and pattern.search(line):
                    findings.append(_finding("secret-literal", "critical", f"{kind} in {name}", "Remove and rotate this secret.", f"{name}:{number}"))
    return findings[:500]


def parse_dependencies(filename: str, content: str) -> list[tuple[str, str, str]]:
    """(ecosystem, name, version) for pinned entries of requirements.txt or package.json."""
    if filename.endswith("package.json"):
        try:
            data = json.loads(content)
        except ValueError as exc:
            raise ValueError("package.json is not valid JSON") from exc
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        return [("npm", n, v.lstrip("^~>=v ")) for n, v in deps.items() if re.match(r"[\^~>=v ]*\d", str(v))]
    pinned = re.findall(r"^\s*([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?\s*[=>~]=\s*([0-9][\w.]*)", content, re.M)
    return [("PyPI", name, version) for name, version in pinned]


async def scan_dependencies(filename: str, content: str) -> dict:
    """Query the OSV database. Only package names and versions leave the machine."""
    packages = parse_dependencies(filename, content)[:300]
    if not packages:
        return {"checked": 0, "findings": []}
    queries = [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in packages]
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(f"{get_settings().osv_url}/v1/querybatch", json={"queries": queries})
            response.raise_for_status()
            results = response.json()["results"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise ValueError("The vulnerability database could not be reached") from exc
    findings = []
    for (_, name, version), result in zip(packages, results):
        if ids := [v["id"] for v in result.get("vulns", [])]:
            findings.append(_finding("vulnerable-dependency", "high", f"{name} {version} has known vulnerabilities",
                                     ", ".join(ids[:8]), f"{filename}: {name}=={version}"))
    return {"checked": len(packages), "findings": findings}
