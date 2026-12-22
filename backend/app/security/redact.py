"""Remove secrets from anything that will be stored, shown, exported or sent to a model."""

import json
import re
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

MASK = "[REDACTED]"

# (kind, pattern). Patterns that keep a prefix put it in group 1.
VALUE_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)),
    ("jwt", re.compile(r"\beyJ[\w-]{6,}\.[\w-]{6,}\.[\w-]{6,}\b")),
    ("bearer_token", re.compile(r"(?i)(\bbearer\s+)(?!\[REDACTED\]|\{)[A-Za-z0-9._~+/=-]{8,}")),
    ("basic_auth", re.compile(r"(?i)(\bbasic\s+)[A-Za-z0-9+/]{12,}={0,2}")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{10,}")),
    ("api_secret_key", re.compile(r"\b(?:sk|rk|pk)[-_](?:live|test|proj)?[-_]?[A-Za-z0-9]{16,}")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("url_credentials", re.compile(r"([a-z][a-z0-9+.-]*://)[^/\s:@\"']+:[^/\s@\"']+(?=@)")),
]
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")

SENSITIVE_KEY = re.compile(
    r"(?i)(passw(or)?d|passwd|\bpwd\b|secret|token|api[-_]?key|apikey|authorization|cookie|csrf|xsrf|"
    r"session[-_]?(id|key)|private[-_]?key|client[-_]?secret|credential|\bssn\b|card[-_]?number|\bcvv\b|\botp\b|^auth$|^sig(nature)?$)"
)
# Names that look sensitive but carry no secret.
HARMLESS_KEY = re.compile(r"(?i)((next|prev|previous|page|continuation|sync)[-_]?(page)?[-_]?token|token[-_]?(type|expir\w*|count|limit)|max[-_]?tokens|(input|output)[-_]?tokens|password[-_]?(required|policy|min\w*))")

SENSITIVE_HEADERS = {"authorization", "proxy-authorization", "cookie", "set-cookie", "x-api-key", "x-auth-token"}


def is_sensitive_key(name: str) -> bool:
    return bool(SENSITIVE_KEY.search(name)) and not HARMLESS_KEY.search(name)


def redact_text(text: str, found: set[str] | None = None) -> str:
    for kind, pattern in VALUE_PATTERNS:
        text, count = pattern.subn(lambda m: (m.group(1) if m.groups() else "") + MASK, text)
        if count and found is not None:
            found.add(kind)
    return text


def redact_value(value, found: set[str] | None = None, key: str = ""):
    """Recursively redact a parsed JSON value. Types of non-secret fields are preserved."""
    if isinstance(value, dict):
        return {k: redact_value(v, found, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(v, found, key) for v in value]
    if key and is_sensitive_key(key) and value not in (None, "", True, False):
        if found is not None:
            found.add(f"field:{key.lower()}")
        return MASK
    return redact_text(value, found) if isinstance(value, str) else value


def redact_pairs(pairs, found: set[str] | None = None) -> list[list[str]]:
    result = []
    for name, value in pairs:
        if is_sensitive_key(name) and value:
            if found is not None:
                found.add(f"param:{name.lower()}")
            result.append([name, MASK])
        else:
            result.append([name, redact_text(value, found)])
    return result


def redact_headers(headers: dict, found: set[str] | None = None) -> dict:
    result = {}
    for name, value in headers.items():
        lower = name.lower()
        if lower.startswith(":"):
            continue
        if lower in SENSITIVE_HEADERS or is_sensitive_key(lower):
            if found is not None:
                found.add(f"header:{lower}")
            scheme = value.split(" ", 1)[0] if lower == "authorization" and " " in value else ""
            result[lower] = f"{scheme} {MASK}".strip()
        else:
            result[lower] = redact_text(value, found)
    return result


def redact_url(url: str, found: set[str] | None = None) -> str:
    parts = urlsplit(url)
    netloc = parts.netloc.rsplit("@", 1)[-1]
    query = "&".join(
        f"{quote(k, safe='[]')}={quote(v, safe='[],:')}"
        for k, v in redact_pairs(parse_qsl(parts.query, keep_blank_values=True), found)
    )
    return urlunsplit((parts.scheme, netloc, redact_text(parts.path, found), query, ""))


def redact_body(body: str | None, content_type: str = "", found: set[str] | None = None) -> str | None:
    if not body:
        return body
    stripped = body.lstrip()
    if "json" in content_type or stripped[:1] in "{[":
        try:
            return json.dumps(redact_value(json.loads(body), found), ensure_ascii=False)
        except ValueError:
            pass
    if "x-www-form-urlencoded" in content_type:
        return "&".join(f"{k}={v}" for k, v in redact_pairs(parse_qsl(body, keep_blank_values=True), found))
    if "multipart/form-data" in content_type:
        return "[multipart body omitted]"
    # Truncated JSON and other text: mask `"password": "..."` and `token=...` shapes too.
    body = re.sub(
        r'(?i)("?[\w-]*(?:passw(?:or)?d|secret|token|api[-_]?key|csrf)[\w-]*"?\s*[:=]\s*)("[^"]*"?|\'[^\']*\'?)',
        lambda m: m.group(1) + f'"{MASK}"',
        body,
    )
    return redact_text(body, found)


def redact_for_ai(value):
    """Second pass before anything reaches a model: secrets plus e-mail addresses."""
    text = value if isinstance(value, str) else json.dumps(redact_value(value), default=str)
    return EMAIL.sub("[EMAIL]", redact_text(text))
