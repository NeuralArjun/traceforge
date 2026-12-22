"""Compare two endpoint inventories and grade each change."""

from app.generators.openapi import operation_id

INFO, MINOR, RISKY, BREAKING = "Informational", "Minor", "Potentially breaking", "Breaking"
ORDER = [INFO, MINOR, RISKY, BREAKING]


def _fields(schema: dict | None, prefix: str = "") -> dict[str, tuple[frozenset, bool]]:
    """Flatten a JSON Schema to {path: (types, required)}."""
    result: dict = {}
    if not schema:
        return result
    kind = schema.get("type", [])
    if not prefix:
        result["(root)"] = (frozenset(kind if isinstance(kind, list) else [kind]), True)
    for name, child in (schema.get("properties") or {}).items():
        types = child.get("type", [])
        path = f"{prefix}{name}"
        result[path] = (frozenset(types if isinstance(types, list) else [types]), name in schema.get("required", []))
        result |= _fields(child, f"{path}.")
    if items := schema.get("items"):
        path = f"{prefix.rstrip('.')}[]"
        types = items.get("type", [])
        result[path] = (frozenset(types if isinstance(types, list) else [types]), True)
        result |= _fields(items, f"{path}.")
    return result


def _parent(path: str) -> str:
    return path.rsplit(".", 1)[0] if "." in path else ""


def _show(types: frozenset) -> str:
    return "|".join(sorted(t for t in types if t)) or "any"


def _compare_schema(add, where: str, old: dict | None, new: dict | None, request: bool) -> None:
    a, b = _fields(old), _fields(new)
    if not a or not b:
        return
    removed, added = [p for p in a if p not in b], [p for p in b if p not in a]
    # A lone removal and addition with the same type under one parent is most likely a rename.
    for path in list(removed):
        twins = [c for c in added if _parent(c) == _parent(path) and b[c][0] == a[path][0]]
        siblings = [c for c in removed if _parent(c) == _parent(path) and a[c][0] == a[path][0]]
        if len(twins) == 1 and len(siblings) == 1:
            add("renamed_field", BREAKING, f"{where} field `{path}` appears renamed to `{twins[0]}`")
            removed.remove(path)
            added.remove(twins[0])
    for path in removed:
        if any(path.startswith(f"{p}.") for p in removed):
            continue
        add("removed_field", RISKY if request else BREAKING, f"{where} field `{path}` was removed")
    for path in added:
        if any(path.startswith(f"{p}.") for p in added):
            continue
        if request and b[path][1]:
            add("new_field", BREAKING, f"{where} now sends required field `{path}`")
        else:
            add("new_field", MINOR, f"{where} has new field `{path}`")
    for path in a.keys() & b.keys():
        (old_types, old_required), (new_types, new_required) = a[path], b[path]
        if old_types != new_types:
            if new_types - old_types == {"null"}:
                add("nullable", RISKY, f"{where} field `{path}` can now be null")
            else:
                severity = BREAKING if not {"null"} & (old_types ^ new_types) or len(old_types) == 1 else RISKY
                add("type_changed", severity, f"{where} field `{path}` changed type {_show(old_types)} → {_show(new_types)}")
        if old_required != new_required:
            if request:
                add("required_changed", BREAKING if new_required else MINOR,
                    f"{where} field `{path}` is now {'required' if new_required else 'optional'}")
            else:
                add("required_changed", INFO if new_required else RISKY,
                    f"{where} field `{path}` is now {'always present' if new_required else 'sometimes missing'}")


def _align_hosts(base: list[dict], head: list[dict]) -> list[dict]:
    """The same API served from another host or port (staging vs production) still lines up."""
    old_hosts, new_hosts = {e["host"] for e in base}, {e["host"] for e in head}
    if len(old_hosts) == len(new_hosts) == 1 and old_hosts != new_hosts:
        host = next(iter(old_hosts))
        return [{**e, "host": host} for e in head]
    return head


def compare(base: list[dict], head: list[dict]) -> list[dict]:
    head = _align_hosts(base, head)
    key = lambda e: (e["method"], e["host"], e["path_template"])
    old, new = {key(e): e for e in base}, {key(e): e for e in head}
    taken: set[str] = set()
    function = {k: operation_id(e["method"], e["path_template"], taken) for k, e in old.items()}
    changes: list[dict] = []

    def record(endpoint_key, kind, severity, detail, sdk_function=""):
        method, host, path = endpoint_key
        changes.append({"type": kind, "severity": severity, "method": method, "host": host, "path": path,
                        "detail": detail, "function": sdk_function or function.get(endpoint_key, "")})

    removed, added = [k for k in old if k not in new], [k for k in new if k not in old]
    for k in list(removed):
        twin = next((a for a in added if a[1:] == k[1:]), None)
        if twin:
            record(k, "method_changed", BREAKING, f"Method changed from {k[0]} to {twin[0]}")
            removed.remove(k)
            added.remove(twin)
    for k in removed:
        record(k, "removed_endpoint", RISKY, "Endpoint was not observed in the newer capture")
    for k in added:
        record(k, "new_endpoint", INFO, "New endpoint observed", operation_id(k[0], k[2], set()))

    for k in [k for k in old if k in new]:
        # Extractions key statuses as int, stored endpoints as str.
        before, after = ({**e, "response_schemas": {str(c): v for c, v in e["response_schemas"].items()}}
                         for e in (old[k], new[k]))
        add = lambda kind, severity, detail, k=k: record(k, kind, severity, detail)
        succeeded = lambda e: any(200 <= s < 300 for s in e["statuses"])
        if succeeded(before) and not succeeded(after) and {404, 410} & set(after["statuses"]):
            add("removed_endpoint", BREAKING, "Endpoint now answers 404/410")
            continue
        a_auth, b_auth = set(before["auth"]), set(after["auth"])
        if a_auth != b_auth:
            severity = BREAKING if b_auth - a_auth else MINOR
            add("auth_changed", severity, f"Authentication changed: {', '.join(sorted(a_auth)) or 'none'} → {', '.join(sorted(b_auth)) or 'none'}")
        a_params = {(p["in"], p["name"]): p for p in before["params"]}
        b_params = {(p["in"], p["name"]): p for p in after["params"]}
        for p in a_params.keys() - b_params.keys():
            add("removed_parameter", RISKY, f"{p[0].title()} parameter `{p[1]}` is no longer used")
        for p in b_params.keys() - a_params.keys():
            required = b_params[p]["required"]
            add("new_parameter", BREAKING if required and p[0] == "path" else RISKY if required else INFO,
                f"New {'required ' if required else ''}{p[0]} parameter `{p[1]}`")
        for p in a_params.keys() & b_params.keys():
            x, y = a_params[p], b_params[p]
            if x["schema"].get("type") != y["schema"].get("type"):
                add("parameter_type_changed", BREAKING, f"Parameter `{p[1]}` changed type {x['schema'].get('type')} → {y['schema'].get('type')}")
            if x["required"] != y["required"]:
                add("parameter_required_changed", RISKY if y["required"] else INFO,
                    f"Parameter `{p[1]}` is now {'always sent' if y['required'] else 'optional'}")
        _compare_schema(add, "Request", before["request_schema"], after["request_schema"], True)
        for status in before["response_schemas"]:
            if status.startswith("2") and status in after["response_schemas"]:
                _compare_schema(add, f"Response {status}", before["response_schemas"][status], after["response_schemas"][status], False)
        for status in set(after["statuses"]) - set(before["statuses"]):
            add("new_status", INFO, f"New status code {status}")
        if bool(before["pagination"]) != bool(after["pagination"]):
            add("structure_changed", RISKY, "Pagination behaviour changed")

    return sorted(changes, key=lambda c: (-ORDER.index(c["severity"]), c["path"], c["method"]))


def summarize(changes: list[dict]) -> dict:
    return {
        "total": len(changes),
        **{level: sum(c["severity"] == level for c in changes) for level in ORDER},
        "affected_functions": sorted({c["function"] for c in changes if c["function"] and c["severity"] in (RISKY, BREAKING)}),
    }
