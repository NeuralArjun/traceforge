"""Python (stdlib only), JavaScript and TypeScript (built-in fetch) SDKs."""

import json
import re

from app.generators.sdk import model as m

# ---------------------------------------------------------------- Python

PY_TYPES = {"str": "str", "int": "int", "float": "float", "bool": "bool", "any": "Any"}


def py_type(kind) -> str:
    if isinstance(kind, tuple):
        return f"list[{py_type(kind[1])}]" if kind[0] == "list" else kind[1]
    return PY_TYPES[kind]


def py_decode(kind, expr: str) -> str:
    if isinstance(kind, tuple):
        if kind[0] == "model":
            return f"{kind[1]}.from_dict({expr})"
        inner = py_decode(kind[1], "item")
        return expr if inner == "item" else f"[{inner} for item in ({expr} or [])]"
    return expr


def py_models(ir) -> str:
    out = ['"""Typed models inferred from observed payloads."""', "",
           "from __future__ import annotations", "", "from dataclasses import dataclass", "from typing import Any", ""]
    for item in ir["models"]:
        out += ["", "@dataclass", f"class {item['name']}:"]
        for f in item["fields"]:
            out.append(f"    {f['name']}: {py_type(f['type'])}" if f["required"] else f"    {f['name']}: {py_type(f['type'])} | None = None")
        args = []
        for f in item["fields"]:
            got = f'data.get("{f["wire"]}")'
            decoded = py_decode(f["type"], got)
            args.append(f"            {f['name']}={decoded if decoded == got else f'None if {got} is None else {decoded}'},")
        out += ["", "    @classmethod", f"    def from_dict(cls, data: dict) -> {item['name']}:",
                "        if not isinstance(data, dict):", "            return data", "        return cls(", *args, "        )", ""]
    return "\n".join(out) + "\n"


PY_RUNTIME = '''
class ApiError(Exception):
    def __init__(self, status: int, message: str, body: str = ""):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.body = body


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _urllib_transport(method, url, headers, body, timeout):
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read().decode("utf-8", "replace")
'''


def python_sdk(ir) -> dict:
    pkg, env = ir["module"], ir["env"]
    methods = []
    for op in ir["operations"]:
        args = [f"{p['name']}: {PY_TYPES[p['type']]}" for p in op["path_params"]]
        args += [f"{p['name']}: {PY_TYPES[p['type']]}" for p in op["query"] + op["headers"] if p["required"]]
        if op["has_body"]:
            args.append("body: Any = None")
        args += [f"{p['name']}: {PY_TYPES[p['type']]} | None = None" for p in op["query"] + op["headers"] if not p["required"]]
        signature = ", ".join(["self", *args])
        path = op["path"]
        for p in op["path_params"]:
            path = path.replace("{" + p["wire"] + "}", "{quote(str(%s), safe='')}" % p["name"])
        query = "{" + ", ".join(f'"{p["wire"]}": {p["name"]}' for p in op["query"]) + "}"
        headers = "{" + ", ".join(f'"{p["wire"]}": {p["name"]}' for p in op["headers"]) + "}"
        literal = f'f"{path}"' if op["path_params"] else f'"{path}"'
        body = "body" if op["has_body"] else "None"
        call = f'self.request("{op["method"]}", {literal}, {query}, {body}, {headers})'
        decoded = py_decode(op["response_type"], "data")
        methods.append(
            f'    def {op["name"]}({signature}) -> {py_type(op["response_type"])}:\n'
            f'        """{op["method"]} {op["path"]}"""\n'
            + (f"        return {call}\n" if decoded == "data" else f"        data = {call}\n        return {decoded}\n")
        )
        if page := op["pagination"]:
            names = [a.split(":")[0] for a in args]
            forwarded = ", ".join(f"{n}={n}" for n in names if n != m.snake(page["param"]))
            start = {"page": "1", "offset": "0", "cursor": "None"}[page["style"]]
            items = f'data.get("{page["items"]}", [])' if page["items"] else "data"
            query_page = query.replace(f'"{page["param"]}": {m.snake(page["param"])}', f'"{page["param"]}": position')
            signature_page = ", ".join(["self", *[a for a in args if not a.startswith(m.snake(page["param"]) + ":")], "max_pages: int = 100"])
            advance = {
                "page": "if not items:\n                return\n            position += 1",
                "offset": "if not items:\n                return\n            position += len(items)",
                "cursor": f'position = data.get("{page["next"]}")\n            if not position:\n                return',
            }[page["style"]]
            del forwarded
            methods.append(
                f'    def paginate_{op["name"]}({signature_page}):\n'
                f'        """Yield items from every page of {op["path"]}."""\n'
                f"        position = {start}\n"
                f"        for _ in range(max_pages):\n"
                f'            data = self.request("{op["method"]}", {literal}, {query_page}, None, {headers})\n'
                f"            items = {items}\n"
                f"            yield from items\n"
                f"            {advance}\n"
            )

    names = sorted(i["name"] for i in ir["models"])
    imports = f"from .models import {', '.join(names)}\n" if names else ""
    client = f'''"""Client for {ir['title']}."""

from __future__ import annotations

import base64
import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

{imports}
log = logging.getLogger("{pkg}")
RETRY_STATUSES = {{429, 502, 503, 504}}
IDEMPOTENT = {{"GET", "HEAD", "OPTIONS", "PUT", "DELETE"}}

{PY_RUNTIME}

class {ir['client']}:
    def __init__(self, base_url: str | None = None, token: str | None = None, api_key: str | None = None,
                 username: str | None = None, password: str | None = None, cookie: str | None = None,
                 csrf_token: str | None = None, timeout: float = 30, max_retries: int = 2,
                 allow_insecure_http: bool = False, transport=None):
        self.base_url = (base_url or os.getenv("{env}_BASE_URL") or "{ir['base_url']}").rstrip("/")
        parts = urlsplit(self.base_url)
        if parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1") and not allow_insecure_http:
            raise ValueError("Refusing plain HTTP; pass allow_insecure_http=True if you really need it")
        self.token = token or os.getenv("{env}_TOKEN")
        self.api_key = api_key or os.getenv("{env}_API_KEY")
        self.username = username or os.getenv("{env}_USERNAME")
        self.password = password or os.getenv("{env}_PASSWORD")
        self.cookie = cookie or os.getenv("{env}_COOKIE")
        self.csrf_token = csrf_token or os.getenv("{env}_CSRF_TOKEN")
        self.timeout = timeout
        self.max_retries = max_retries
        self._transport = transport or _urllib_transport

    def request(self, method: str, path: str, query: dict | None = None, body: Any = None, headers: dict | None = None) -> Any:
        query = {{k: str(v).lower() if isinstance(v, bool) else v for k, v in (query or {{}}).items() if v is not None}}
        headers = {{k: str(v) for k, v in (headers or {{}}).items() if v is not None}}
        headers["Accept"] = "application/json"
        if self.token:
            headers["Authorization"] = f"Bearer {{self.token}}"
        elif self.username and self.password:
            headers["Authorization"] = "Basic " + base64.b64encode(f"{{self.username}}:{{self.password}}".encode()).decode()
{_py_extra_auth(ir)}        if self.cookie:
            headers["Cookie"] = self.cookie
        if self.csrf_token and method not in ("GET", "HEAD", "OPTIONS"):
            headers["X-CSRF-Token"] = self.csrf_token
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        url = self.base_url + path + (f"?{{urlencode(query)}}" if query else "")

        for attempt in range(self.max_retries + 1):
            try:
                status, response_headers, text = self._transport(method, url, headers, payload, self.timeout)
            except OSError as error:
                if method not in IDEMPOTENT or attempt == self.max_retries:
                    raise ApiError(0, f"network error: {{error}}") from error
                time.sleep(2**attempt)
                continue
            log.debug("%s %s -> %s", method, path, status)
            if status in RETRY_STATUSES and method in IDEMPOTENT and attempt < self.max_retries:
                wait = {{k.lower(): v for k, v in response_headers.items()}}.get("retry-after", "")
                time.sleep(min(int(wait), 30) if wait.isdigit() else 2**attempt)
                continue
            if status >= 300:
                raise ApiError(status, "request failed", text)
            if not text:
                return None
            try:
                return json.loads(text)
            except ValueError:
                return text

{chr(10).join(methods)}'''

    subject = m.test_subject(ir)
    args = ", ".join(repr({"str": "x", "int": 1, "float": 1.5, "bool": True, "any": "x"}[p["type"]])
                     for p in subject["path_params"])
    required = ", ".join(f"{p['name']}={({'str': 'x', 'int': 1, 'float': 1.5, 'bool': True, 'any': 'x'}[p['type']])!r}"
                         for p in subject["query"] + subject["headers"] if p["required"])
    call = f"client.{subject['name']}({', '.join(filter(None, [args, required]))})"
    tests = f'''import unittest

from {pkg} import ApiError, {ir['client']}


def client_returning(*responses):
    calls, queue = [], list(responses)

    def transport(method, url, headers, body, timeout):
        calls.append((method, url, headers))
        return queue.pop(0)

    return {ir['client']}(base_url="https://api.test", token="test-token", transport=transport), calls


class ClientTests(unittest.TestCase):
    def test_sends_request_and_decodes(self):
        client, calls = client_returning((200, {{}}, {m.example_body(ir, subject)!r}))
        self.assertIsNotNone({call})
        method, url, headers = calls[0]
        self.assertEqual(method, "{subject['method']}")
        self.assertTrue(url.startswith("https://api.test/"))
        self.assertEqual(headers["Authorization"], "Bearer test-token")

    def test_raises_api_error(self):
        client, _ = client_returning((404, {{}}, "missing"))
        with self.assertRaises(ApiError) as caught:
            {call}
        self.assertEqual(caught.exception.status, 404)

    def test_retries_idempotent_requests(self):
        client, calls = client_returning((503, {{"Retry-After": "0"}}, ""), (200, {{}}, "{{}}"))
        client.request("GET", "/health")
        self.assertEqual(len(calls), 2)

    def test_does_not_retry_post(self):
        client, calls = client_returning((503, {{}}, ""))
        with self.assertRaises(ApiError):
            client.request("POST", "/items", body={{}})
        self.assertEqual(len(calls), 1)

    def test_refuses_plain_http(self):
        with self.assertRaises(ValueError):
            {ir['client']}(base_url="http://api.example.com")


if __name__ == "__main__":
    unittest.main()
'''
    pyproject = f'''[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "{ir['slug']}-sdk"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = []

[tool.setuptools]
packages = ["{pkg}"]
'''
    usage = f"from {pkg} import {ir['client']}\n\nclient = {ir['client']}()  # reads {env}_* variables\nprint({call})"
    files = m.common_files(ir, "Python", "pip install .", "python -m unittest discover -s tests", usage, "python",
                           ["__pycache__/", "*.egg-info/", "dist/", "build/"])
    files |= {
        f"{pkg}/__init__.py": f"from .client import ApiError, {ir['client']}\n\n__all__ = [\"ApiError\", \"{ir['client']}\"]\n",
        f"{pkg}/client.py": client, f"{pkg}/models.py": py_models(ir),
        "tests/test_client.py": tests, "pyproject.toml": pyproject,
    }
    return files


def _py_extra_auth(ir) -> str:
    key = ir["api_key"]
    if not key:
        return ""
    target = "query" if key["in"] == "query" else "headers"
    return f'        if self.api_key:\n            {target}["{key["name"]}"] = self.api_key\n'


# ---------------------------------------------------------------- JavaScript / TypeScript

TS_TYPES = {"str": "string", "int": "number", "float": "number", "bool": "boolean", "any": "unknown"}


def ts_type(kind, prefix: str = "") -> str:
    if isinstance(kind, tuple):
        return f"{ts_type(kind[1], prefix)}[]" if kind[0] == "list" else prefix + kind[1]
    return TS_TYPES[kind]


def _prop(wire: str) -> str:
    return wire if re.fullmatch(r"[A-Za-z_$][\w$]*", wire) else f'"{wire}"'


def js_sdk(ir, typed: bool) -> dict:
    env, ext = ir["env"], "ts" if typed else "js"
    t = (lambda s: s) if typed else (lambda s: "")
    methods = []
    for op in ir["operations"]:
        args = [(p["name"], TS_TYPES[p["type"]]) for p in op["path_params"]]
        names = [m.camel(n) for n, _ in args]
        sig = [f"{n}{t(': ' + ty)}" for n, (_, ty) in zip(names, args)]
        if op["has_body"]:
            sig.append(f"body{t('?: ' + ts_type(op['body_type']))}{'' if typed else ''}")
        options = op["query"] + op["headers"]
        if options:
            shape = "; ".join(f"{m.camel(p['name'])}{'' if p['required'] else '?'}: {TS_TYPES[p['type']]}" for p in options)
            default = "" if any(p["required"] for p in options) else " = {}"
            sig.append(f"params{t(': { ' + shape + ' }')}{default}")
        path = op["path"]
        for p, name in zip(op["path_params"], names):
            path = path.replace("{" + p["wire"] + "}", "${encodeURIComponent(String(%s))}" % name)
        literal = f"`{path}`" if op["path_params"] else f'"{path}"'
        query = "{ " + ", ".join(f'"{p["wire"]}": params.{m.camel(p["name"])}' for p in op["query"]) + " }"
        headers = "{ " + ", ".join(f'"{p["wire"]}": params.{m.camel(p["name"])}' for p in op["headers"]) + " }"
        body = "body" if op["has_body"] else "undefined"
        returns = ts_type(op["response_type"])
        doc = f"  /** {op['method']} {op['path']}" + ("" if typed else f"\n   * @returns {{Promise<{ts_type(op['response_type'], 'import(\"./types.js\").')}>}}\n  ") + " */"
        methods.append(
            f"{doc}\n  {m.camel(op['name'])}({', '.join(sig)}){t(': Promise<' + returns + '>')} {{\n"
            f'    return this.request("{op["method"]}", {literal}, {query}, {body}, {headers});\n  }}\n'
        )
        if page := op["pagination"]:
            start = {"page": "1", "offset": "0", "cursor": "undefined"}[page["style"]]
            items = f'data["{page["items"]}"] ?? []' if page["items"] else "data"
            paged = query.replace(f'"{page["param"]}": params.{m.camel(m.snake(page["param"]))}', f'"{page["param"]}": position')
            advance = {
                "page": "if (!items.length) return;\n      position += 1;",
                "offset": "if (!items.length) return;\n      position += items.length;",
                "cursor": f'position = data["{page["next"]}"];\n      if (!position) return;',
            }[page["style"]]
            psig = [s for s in sig]
            methods.append(
                f"  async *paginate{m.pascal(op['name'])}({', '.join(psig)}) {{\n"
                f"    let position{t(': any')} = {start};\n"
                f"    for (let page = 0; page < 100; page++) {{\n"
                f"      const data{t(': any')} = await this.request(\"{op['method']}\", {literal}, {paged}, undefined, {headers});\n"
                f"      const items = {items};\n      yield* items;\n      {advance}\n    }}\n  }}\n"
            )

    names = sorted(i["name"] for i in ir["models"])
    used = [n for n in names if re.search(rf"\b{n}\b", "".join(methods))]
    type_import = f'import type {{ {", ".join(used)} }} from "./types.ts";\n' if typed and used else ""
    key = ir["api_key"]
    extra = ""
    if key:
        target = "params" if key["in"] == "query" else "headers"
        extra = (f'    if (this.apiKey) params.set("{key["name"]}", this.apiKey);\n' if target == "params"
                 else f'    if (this.apiKey) headers["{key["name"]}"] = this.apiKey;\n')

    fields = "" if not typed else "".join(f"  {f};\n" for f in (
        "baseUrl: string", "token?: string", "apiKey?: string", "username?: string", "password?: string",
        "cookie?: string", "csrfToken?: string", "timeoutMs: number", "maxRetries: number", "transport: typeof fetch"))
    client = f'''{type_import}
const env = (name{t(': string')}) => globalThis.process?.env?.[name];
const RETRY = new Set([429, 502, 503, 504]);
const IDEMPOTENT = new Set(["GET", "HEAD", "OPTIONS", "PUT", "DELETE"]);
const sleep = (ms{t(': number')}) => new Promise((resolve) => setTimeout(resolve, ms));

export class ApiError extends Error {{
{"  status: number;" + chr(10) + "  body: string;" + chr(10) if typed else ""}  constructor(status{t(': number')}, message{t(': string')}, body{t(': string')} = "") {{
    super(`HTTP ${{status}}: ${{message}}`);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }}
}}

export class {ir['client']} {{
{fields}  constructor(options{t(': Record<string, any>')} = {{}}) {{
    this.baseUrl = (options.baseUrl ?? env("{env}_BASE_URL") ?? "{ir['base_url']}").replace(/\\/+$/, "");
    const url = new URL(this.baseUrl);
    if (url.protocol !== "https:" && !["localhost", "127.0.0.1"].includes(url.hostname) && !options.allowInsecureHttp) {{
      throw new Error("Refusing plain HTTP; set allowInsecureHttp if you really need it");
    }}
    this.token = options.token ?? env("{env}_TOKEN");
    this.apiKey = options.apiKey ?? env("{env}_API_KEY");
    this.username = options.username ?? env("{env}_USERNAME");
    this.password = options.password ?? env("{env}_PASSWORD");
    this.cookie = options.cookie ?? env("{env}_COOKIE");
    this.csrfToken = options.csrfToken ?? env("{env}_CSRF_TOKEN");
    this.timeoutMs = options.timeoutMs ?? 30000;
    this.maxRetries = options.maxRetries ?? 2;
    this.transport = options.fetch ?? fetch.bind(globalThis);
  }}

  async request(method{t(': string')}, path{t(': string')}, query{t(': Record<string, unknown>')} = {{}}, body{t('?: unknown')}{'' if typed else ''}, extra{t(': Record<string, unknown>')} = {{}}){t(': Promise<any>')} {{
    const headers{t(': Record<string, string>')} = {{ accept: "application/json" }};
    for (const [k, v] of Object.entries(extra)) if (v !== undefined) headers[k] = String(v);
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null) params.set(k, String(v));
    if (this.token) headers.authorization = `Bearer ${{this.token}}`;
    else if (this.username && this.password) headers.authorization = `Basic ${{btoa(`${{this.username}}:${{this.password}}`)}}`;
{extra}    if (this.cookie) headers.cookie = this.cookie;
    if (this.csrfToken && !["GET", "HEAD", "OPTIONS"].includes(method)) headers["x-csrf-token"] = this.csrfToken;
    if (body !== undefined) headers["content-type"] = "application/json";
    const search = params.toString();
    const url = this.baseUrl + path + (search ? `?${{search}}` : "");

    for (let attempt = 0; ; attempt++) {{
      const canRetry = IDEMPOTENT.has(method) && attempt < this.maxRetries;
      let response{t(': Response')};
      try {{
        response = await this.transport(url, {{
          method, headers, redirect: "manual",
          body: body === undefined ? undefined : JSON.stringify(body),
          signal: AbortSignal.timeout(this.timeoutMs),
        }});
      }} catch (error) {{
        if (!canRetry) throw new ApiError(0, `network error: ${{error}}`);
        await sleep(1000 * 2 ** attempt);
        continue;
      }}
      console.debug(`${{method}} ${{path}} -> ${{response.status}}`);
      if (RETRY.has(response.status) && canRetry) {{
        const wait = Number(response.headers.get("retry-after") ?? 2 ** attempt);
        await sleep(1000 * Math.min(Number.isFinite(wait) ? wait : 1, 30));
        continue;
      }}
      const text = await response.text();
      if (response.status >= 300 || response.status === 0) throw new ApiError(response.status, "request failed", text);
      if (!text) return undefined;
      try {{
        return JSON.parse(text);
      }} catch {{
        return text;
      }}
    }}
  }}

{chr(10).join(methods)}}}
'''
    types = []
    for item in ir["models"]:
        if typed:
            body = "".join(f"  {_prop(f['wire'])}{'' if f['required'] else '?'}: {ts_type(f['type'])};\n" for f in item["fields"])
            types.append(f"export interface {item['name']} {{\n{body}}}\n")
        else:
            body = "".join(f" * @property {{{ts_type(f['type'])}}} {f['wire'] if f['required'] else '[' + f['wire'] + ']'}\n" for f in item["fields"])
            types.append(f"/**\n * @typedef {{object}} {item['name']}\n{body} */\n")
    types_file = "\n".join(types) + ("" if typed else "export {};\n")

    subject = m.test_subject(ir)
    values = {"str": '"x"', "int": "1", "float": "1.5", "bool": "true", "any": '"x"'}
    call_args = [values[p["type"]] for p in subject["path_params"]]
    if subject["has_body"]:
        call_args.append("undefined")
    needed = ", ".join(f"{m.camel(p['name'])}: {values[p['type']]}" for p in subject["query"] + subject["headers"] if p["required"])
    if needed:
        call_args.append("{ " + needed + " }")
    call = f"client.{m.camel(subject['name'])}({', '.join(call_args)})"
    tests = f'''import assert from "node:assert/strict";
import test from "node:test";
import {{ ApiError, {ir['client']} }} from "../src/client.{ext}";

function clientReturning(...responses{t(': Response[]')}) {{
  const calls{t(': [string, any][]')} = [];
  const fakeFetch = async (url{t(': any')}, init{t(': any')}) => {{
    calls.push([String(url), init]);
    return responses.shift(){t('!')};
  }};
  const client = new {ir['client']}({{ baseUrl: "https://api.test", token: "test-token", fetch: fakeFetch }});
  return {{ client, calls }};
}}

test("sends the request and parses the response", async () => {{
  const {{ client, calls }} = clientReturning(new Response({json.dumps(m.example_body(ir, subject))}));
  assert.ok(await {call});
  assert.ok(calls[0][0].startsWith("https://api.test/"));
  assert.equal(calls[0][1].headers.authorization, "Bearer test-token");
}});

test("raises ApiError", async () => {{
  const {{ client }} = clientReturning(new Response("missing", {{ status: 404 }}));
  await assert.rejects(() => {call}, (error{t(': any')}) => error instanceof ApiError && error.status === 404);
}});

test("retries idempotent requests only", async () => {{
  const get = clientReturning(new Response("", {{ status: 503, headers: {{ "retry-after": "0" }} }}), new Response("{{}}"));
  await get.client.request("GET", "/health");
  assert.equal(get.calls.length, 2);
  const post = clientReturning(new Response("", {{ status: 503 }}));
  await assert.rejects(() => post.client.request("POST", "/items", {{}}, {{}}));
  assert.equal(post.calls.length, 1);
}});

test("refuses plain http", () => {{
  assert.throws(() => new {ir['client']}({{ baseUrl: "http://api.example.com" }}));
}});
'''
    package = {
        "name": f"{ir['slug']}-sdk", "version": "0.1.0", "type": "module", "exports": f"./src/client.{ext}",
        "scripts": {"test": f"node --test tests/client.test.{ext}"}, "engines": {"node": ">=22.6" if typed else ">=20"},
    }
    if typed:
        package["devDependencies"] = {"typescript": "^5.6", "@types/node": "^22"}
    language = "TypeScript" if typed else "JavaScript"
    usage = f'import {{ {ir["client"]} }} from "./src/client.{ext}";\n\nconst client = new {ir["client"]}(); // reads {env}_* variables\nconsole.log(await {call});'
    files = m.common_files(ir, language, "npm install", "npm test", usage, ext, ["node_modules/", "dist/"])
    files |= {
        f"src/client.{ext}": client, f"src/types.{ext}": types_file, f"tests/client.test.{ext}": tests,
        "package.json": json.dumps(package, indent=2) + "\n",
    }
    if typed:
        files["tsconfig.json"] = json.dumps({"compilerOptions": {
            "target": "es2022", "module": "nodenext", "strict": False, "noEmit": True, "lib": ["es2022", "dom"],
            "allowImportingTsExtensions": True, "types": ["node"]}, "include": ["src", "tests"]}, indent=2) + "\n"
    return files
