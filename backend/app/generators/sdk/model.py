"""Language-neutral description of an SDK, plus files every language shares.

Names and paths originate in captured traffic, so they are untrusted: everything that reaches
generated source passes the allowlists here, which exclude quotes, backslashes and newlines.
"""

import json
import re
from collections import Counter

from app.generators.openapi import operation_id

SAFE_WIRE = re.compile(r"^[A-Za-z0-9_@$][A-Za-z0-9_@$.:\- ]{0,79}$")
SAFE_PATH = re.compile(r"[^A-Za-z0-9_\-./{}~:@]")
SAFE_HOST = re.compile(r"^[a-z0-9.\-]+(:\d{1,5})?$|^\[[0-9a-f:]+\](:\d{1,5})?$")
RESERVED = set("""abstract and args as assert async await base bool body break case catch chan class client config const
continue data def default del delete do double echo elif else end enum error event except export extends false final
finally float fn for foreach from func function global go goto if implements import in input int interface internal is
lambda let list long map match module namespace new nil none not null object or out package params pass print private
protected public raise range ref require return select self static string struct super switch template this throw
timeout transient true try type typeof use using var void volatile while with yield""".split())
TAKEN_TYPES = set("Client Error ApiError Config Object String List Map Type Task Request Response Json Boolean Int Float Array Hash Struct Transport".split())


def words(name: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(name))
    return [w.lower() for w in re.findall(r"[A-Za-z0-9]+", spaced)] or ["field"]


def snake(name: str) -> str:
    value = "_".join(words(name))
    if value[0].isdigit():
        value = f"p_{value}"
    return f"{value}_" if value in RESERVED else value


def pascal(name: str) -> str:
    value = "".join(w.capitalize() for w in words(name))
    return f"N{value}" if value[0].isdigit() else value


def camel(name: str) -> str:
    value = pascal(name)
    value = value[0].lower() + value[1:]
    return f"{value}_" if value in RESERVED else value


def unique(name: str, taken: set[str]) -> str:
    candidate, counter = name, 2
    while candidate.lower() in taken:
        candidate, counter = f"{name}{counter}", counter + 1
    taken.add(candidate.lower())
    return candidate


class Builder:
    def __init__(self):
        self.models: list[dict] = []
        self.names: set[str] = set()

    def type_of(self, schema: dict | None, hint: str):
        if not schema:
            return "any"
        kind = schema.get("type")
        if isinstance(kind, list):
            real = [k for k in kind if k != "null"]
            if len(real) != 1:
                return "any"
            kind = real[0]
        if kind == "array":
            return ("list", self.type_of(schema.get("items"), hint.removesuffix("s") or hint))
        if kind == "object":
            return self.model(schema, hint)
        return {"string": "str", "integer": "int", "number": "float", "boolean": "bool"}.get(kind, "any")

    def model(self, schema: dict, hint: str):
        properties = {k: v for k, v in (schema.get("properties") or {}).items() if SAFE_WIRE.match(k)}
        if not properties:
            return "any"
        name = pascal(hint)
        name = unique(f"{name}Model" if name in TAKEN_TYPES else name, self.names)
        required, taken, fields = set(schema.get("required", [])), set(), []
        for wire, child in properties.items():
            fields.append({
                "wire": wire, "name": unique(snake(wire), taken), "required": wire in required,
                "type": self.type_of(child, f"{name} {wire}"),
            })
        fields.sort(key=lambda f: not f["required"])
        self.models.append({"name": name, "fields": fields})  # children are appended before parents
        return ("model", name)


def _simple(schema: dict) -> str:
    return {"integer": "int", "number": "float", "boolean": "bool"}.get(schema.get("type"), "str")


def _pagination(endpoint: dict, response_schema: dict | None) -> dict | None:
    info = endpoint.get("pagination")
    if not info or endpoint["method"] != "GET" or not response_schema or info.get("style") == "link":
        return None
    query = [p for p in info.get("params", []) if SAFE_WIRE.match(p)]
    wanted = {"cursor": ("cursor", "after", "page_token", "next_token"), "page": ("page",), "offset": ("offset", "skip")}
    param = next((p for p in query if p.lower() in wanted.get(info["style"], ())), None)
    if not param:
        return None
    items = None
    if response_schema.get("type") != "array":
        items = next((k for k, v in (response_schema.get("properties") or {}).items()
                      if v.get("type") == "array" and SAFE_WIRE.match(k)), None)
        if not items:
            return None
    fields = info.get("response_fields", [])
    next_field = next((f for f in fields if f in ("next_cursor", "nextCursor", "next_page_token", "nextPageToken", "next")), None)
    if info["style"] == "cursor" and not next_field:
        return None
    return {"style": info["style"], "param": param, "items": items, "next": next_field}


def build_ir(project_name: str, endpoints: list[dict], host: str | None = None) -> dict:
    if not endpoints:
        raise ValueError("No endpoints to generate from. Capture some traffic first.")
    hosts = Counter(e["host"] for e in endpoints)
    host = host or hosts.most_common(1)[0][0]
    if not SAFE_HOST.match(host) or host not in hosts:
        raise ValueError("Unknown or unsupported host")
    selected = [e for e in endpoints if e["host"] == host]
    slug = "-".join(words(project_name))[:40] or "api"
    if slug[0].isdigit():
        slug = f"api-{slug}"

    builder, operations, taken_ops, auth = Builder(), [], set(), set()
    for endpoint in selected:
        path = SAFE_PATH.sub(lambda m: "".join(f"%{b:02X}" for b in m.group(0).encode()), endpoint["path_template"])
        name = operation_id(endpoint["method"], path, taken_ops)
        arg_names: set[str] = set()
        params = {"path": [], "query": [], "header": []}
        for param in endpoint["params"]:
            if not SAFE_WIRE.match(param["name"]):
                continue
            params[param["in"]].append({
                "wire": param["name"], "name": unique(snake(param["name"]), arg_names),
                "type": _simple(param["schema"]), "required": param["required"] or param["in"] == "path",
            })
        for segment in re.findall(r"\{([^}]*)\}", path):
            if segment not in {p["wire"] for p in params["path"]}:
                params["path"].append({"wire": segment, "name": unique(snake(segment), arg_names), "type": "str", "required": True})
        success = next((s for c, s in sorted(endpoint["response_schemas"].items()) if c.startswith("2")), None)
        body_schema = endpoint.get("request_schema")
        auth |= set(endpoint["auth"])
        operations.append({
            "name": name, "method": endpoint["method"], "path": path, "path_params": params["path"],
            "query": sorted(params["query"], key=lambda p: not p["required"]), "headers": params["header"],
            "has_body": endpoint["method"] in ("POST", "PUT", "PATCH"),
            "body_type": builder.type_of(body_schema, f"{name} request"),
            "response_type": builder.type_of(success, f"{name} response"),
            "pagination": _pagination(endpoint, success),
        })

    api_key = next((a.split(":", 2)[1:] for a in sorted(auth) if a.startswith("apiKey:")), None)
    if api_key and not SAFE_WIRE.match(api_key[1]):
        api_key = None
    return {
        "title": " ".join(words(project_name)).title()[:80], "slug": slug, "module": snake(slug),
        "client": f"{pascal(slug)}Client", "env": snake(slug).upper().rstrip("_"),
        "base_url": f"{selected[0]['scheme']}://{host}", "host": host,
        "skipped_hosts": sorted(h for h in hosts if h != host),
        "auth": sorted(auth), "api_key": {"in": api_key[0], "name": api_key[1]} if api_key else None,
        "operations": operations, "models": builder.models,
    }


def example(kind, models: dict, depth: int = 0):
    """A minimal JSON value of a type, used by the generated unit tests."""
    if isinstance(kind, tuple):
        if kind[0] == "list":
            return [example(kind[1], models, depth + 1)] if depth < 4 else []
        if depth > 4:
            return {}
        return {f["wire"]: example(f["type"], models, depth + 1) for f in models[kind[1]]["fields"]}
    return {"str": "sample", "int": 1, "float": 1.5, "bool": True, "any": "sample"}[kind]


def test_subject(ir: dict) -> dict:
    ops = ir["operations"]
    return next((o for o in ops if o["method"] == "GET"), ops[0])


def example_body(ir: dict, op: dict) -> str:
    return json.dumps(example(op["response_type"], {m["name"]: m for m in ir["models"]}))


def env_names(ir: dict) -> list[tuple[str, str]]:
    prefix = ir["env"]
    names = [(f"{prefix}_BASE_URL", ir["base_url"])]
    if "bearer" in ir["auth"]:
        names.append((f"{prefix}_TOKEN", ""))
    if ir["api_key"]:
        names.append((f"{prefix}_API_KEY", ""))
    if "basic" in ir["auth"]:
        names += [(f"{prefix}_USERNAME", ""), (f"{prefix}_PASSWORD", "")]
    if "cookie" in ir["auth"]:
        names.append((f"{prefix}_COOKIE", ""))
    if "csrf-token" in ir["auth"]:
        names.append((f"{prefix}_CSRF_TOKEN", ""))
    return names


def common_files(ir: dict, language: str, install: str, test: str, usage: str, fence: str, ignore: list[str]) -> dict[str, str]:
    env = "".join(f"{k}={v}\n" for k, v in env_names(ir))
    operations = "\n".join(f"| `{o['name']}` | {o['method']} | `{o['path']}` | {'yes' if o['pagination'] else ''} |" for o in ir["operations"])
    skipped = f"\nEndpoints on other hosts are not included: {', '.join(ir['skipped_hosts'])}.\n" if ir["skipped_hosts"] else ""
    readme = f"""# {ir['title']} {language} SDK

Generated by TraceForge from traffic you were authorized to capture. Review it before use.

## Install

```
{install}
```

## Configure

Copy `.env.example`, fill in your own credentials and export the variables. No captured
credential is included in this package.

## Usage

```{fence}
{usage}
```

## Behaviour

- 30 second timeout, up to 2 retries on 429/502/503/504 for idempotent methods, honouring `Retry-After`.
- Redirects are not followed, so credentials are never forwarded to another host.
- Plain HTTP is refused except for localhost unless you allow it explicitly.
- Logs contain method, path and status only.

## Operations

| Operation | Method | Path | Paginated |
|---|---|---|---|
{operations}
{skipped}
## Tests

```
{test}
```
"""
    return {
        "README.md": readme, ".env.example": env,
        ".gitignore": "\n".join([".env", ".env.*", "!.env.example", *ignore]) + "\n",
    }
