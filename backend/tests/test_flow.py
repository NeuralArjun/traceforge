"""The whole product path against the sample shop: capture → inventory → SDK/docs → test → compare."""

import io
import json
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
from conftest import SHOP_PORT, SHOP_V2_PORT, register
from sample_site import DEMO_TOKEN


@pytest.fixture(scope="module")
def project(client, shop):
    headers = register(client, "flow@example.test")
    ident = client.post("/api/projects", json={"name": "Sample Shop"}, headers=headers).json()["id"]
    for port in (SHOP_PORT, SHOP_V2_PORT):
        reply = client.post(f"/api/projects/{ident}/domains",
                            json={"hostname": "127.0.0.1", "port": port, "attested": True}, headers=headers)
        assert reply.status_code == 201, reply.text
    return ident, headers


def capture(client, project, base: str, expected: str) -> int:
    ident, headers = project
    started = client.post(f"/api/projects/{ident}/browser", json={"url": base + "/"}, headers=headers)
    assert started.status_code == 201, started.text
    session, capture_id = started.json()["id"], started.json()["capture_id"]
    deadline = time.time() + 30
    while time.time() < deadline:
        rows = client.get(f"/api/projects/{ident}/requests?capture_id={capture_id}", headers=headers).json()["items"]
        if any(expected in r["url"] for r in rows):
            break
        time.sleep(0.3)
    assert client.get(f"/api/browser/{session}/screenshot", headers=headers).content[:2] == b"\xff\xd8"
    assert client.delete(f"/api/browser/{session}", headers=headers).status_code == 200
    return capture_id


@pytest.fixture(scope="module")
def captured(client, project, shop):
    first = capture(client, project, shop[0], "/api/me")
    return first


def test_browser_capture_builds_redacted_inventory(client, project, captured):
    ident, headers = project
    endpoints = client.get(f"/api/projects/{ident}/endpoints", headers=headers).json()
    found = {(e["method"], e["path_template"]): e for e in endpoints}
    assert ("GET", "/api/products") in found
    assert ("GET", "/api/me") in found and found[("GET", "/api/me")]["auth"]
    assert found[("GET", "/api/products")]["pagination"]
    assert any(path.startswith("/api/products/{") for _, path in found)
    traffic = client.get(f"/api/projects/{ident}/requests", headers=headers).json()["items"]
    everything = json.dumps([client.get(f"/api/requests/{r['id']}", headers=headers).json() for r in traffic])
    assert DEMO_TOKEN not in everything
    har = client.get(f"/api/projects/{ident}/har", headers=headers).text
    assert DEMO_TOKEN not in har and '"entries"' in har
    imported = client.post(f"/api/projects/{ident}/captures/har",
                           json={"name": "again", "har": json.loads(har)}, headers=headers)
    assert imported.status_code == 201 and imported.json()["requests"] > 0
    client.delete(f"/api/captures/{imported.json()['id']}", headers=headers)


def test_openapi_is_valid_and_editable(client, project, captured):
    ident, headers = project
    spec = client.post(f"/api/projects/{ident}/specs", json={}, headers=headers).json()
    assert spec["errors"] == []
    detail = client.get(f"/api/specs/{spec['id']}", headers=headers).json()
    assert "openapi:" in detail["yaml"] and "/api/products" in detail["markdown"]
    saved = client.put(f"/api/specs/{spec['id']}", json={"content": detail["yaml"]}, headers=headers)
    assert saved.status_code == 200, saved.text
    assert client.put(f"/api/specs/{spec['id']}", json={"content": "openapi: 3"}, headers=headers).status_code == 422
    for kind in ("json", "yaml", "markdown", "schemas"):
        assert client.get(f"/api/specs/{spec['id']}/export?format={kind}", headers=headers).status_code == 200


RUNNERS = {
    "python": ("python", [[sys.executable, "-m", "unittest", "discover", "-s", "tests"]]),
    "javascript": ("node", [["node", "--test", "tests/client.test.js"]]),
    "typescript": ("node", [["node", "--experimental-strip-types", "--test", "tests/client.test.ts"]]),
    "java": ("javac", None),
    "csharp": ("dotnet", [["dotnet", "run", "--project", "tests"]]),
    "powershell": ("powershell", [["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "tests/Client.Tests.ps1"]]),
    "go": ("go", [["go", "test", "./..."]]),
    "php": ("php", [["php", "tests/ClientTest.php"]]),
    "ruby": ("ruby", [["ruby", "test/test_client.rb"]]),
}


@pytest.mark.parametrize("language", list(RUNNERS))
def test_generated_sdk(client, project, captured, language, tmp_path):
    ident, headers = project
    reply = client.post(f"/api/projects/{ident}/sdks", json={"language": language}, headers=headers)
    assert reply.status_code == 201, reply.text
    archive = client.get(f"/api/sdks/{reply.json()['id']}/download", headers=headers).content
    zipfile.ZipFile(io.BytesIO(archive)).extractall(tmp_path)
    text = "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("*") if p.is_file())
    assert DEMO_TOKEN not in text
    for name in ("README.md", ".env.example", ".gitignore"):
        assert (tmp_path / name).is_file(), name
    tool, commands = RUNNERS[language]
    if not shutil.which(tool):
        pytest.skip(f"{tool} is not installed, so the generated {language} tests were not run")
    if language == "java":
        sources = [str(p) for p in tmp_path.rglob("*.java")]
        main = next(p for p in tmp_path.rglob("ClientTest.java"))
        package = next(l for l in main.read_text().splitlines() if l.startswith("package")).split()[1].rstrip(";")
        commands = [["javac", "-d", "out", *sources], ["java", "-ea", "-cp", "out", f"{package}.ClientTest"]]
    for command in commands:
        command = [shutil.which(command[0]) or command[0], *command[1:]]
        run = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=240)
        assert run.returncode == 0, (run.stdout + run.stderr)[-3000:]


def test_playground(client, project, shop, captured):
    ident, headers = project
    client.put(f"/api/projects/{ident}/variables", json={"name": "token", "value": DEMO_TOKEN}, headers=headers)
    request = {"method": "GET", "url": f"{shop[0]}/api/me", "auth": {"type": "bearer", "token": "{{token}}"},
               "assertions": [{"type": "status", "expected": 200},
                              {"type": "json_equals", "target": "$.id", "expected": "42"},
                              {"type": "schema", "expected": {"type": "object", "required": ["name"]}}]}
    reply = client.post(f"/api/projects/{ident}/playground/send", json={"request": request}, headers=headers).json()
    assert reply["passed"], reply["assertions"]
    listed = client.get(f"/api/projects/{ident}/variables", headers=headers).text
    assert DEMO_TOKEN not in listed
    for language in ("curl", "python", "javascript", "typescript"):
        code = client.post("/api/playground/export", json={"request": request, "language": language},
                           headers=headers).json()["code"]
        assert DEMO_TOKEN not in code and "TOKEN" in code
    saved = client.post(f"/api/projects/{ident}/playground/saved",
                        json={"name": "me", "request": request}, headers=headers)
    assert saved.status_code == 201
    assert client.get(f"/api/projects/{ident}/playground/history", headers=headers).json()


def test_security_center_and_assistant(client, project, captured):
    ident, headers = project
    scanned = client.post(f"/api/projects/{ident}/security/scan", headers=headers)
    assert scanned.status_code == 200, scanned.text
    code = client.post(f"/api/projects/{ident}/security/code", headers=headers, json={
        "filename": "bad.py", "content": "import pickle\npickle.loads(x)\nrequests.get(u, verify=False)\n"}).json()
    assert code["findings"] == 2
    findings = client.get(f"/api/projects/{ident}/security/findings", headers=headers).json()
    assert findings and client.patch(f"/api/findings/{findings[0]['id']}", json={"status": "ignored"},
                                     headers=headers).status_code == 200
    assert client.get(f"/api/projects/{ident}/ai/analysis", headers=headers).status_code == 200
    for question in ("Which endpoints require authentication?", "Why would I get a 403?", "Find duplicate requests"):
        answer = client.post(f"/api/projects/{ident}/ai/chat", json={"message": question}, headers=headers)
        assert answer.status_code == 200, answer.text
        assert answer.json()["message"]["content"]


def test_change_detection_and_approved_regeneration(client, project, shop, captured):
    ident, headers = project
    newer = capture(client, project, shop[1], "/api/categories")
    report = client.post(f"/api/projects/{ident}/changes", headers=headers,
                         json={"base_capture_id": captured, "head_capture_id": newer})
    assert report.status_code == 201, report.text
    changes = report.json()["changes"]
    # The two shops differ only by port, so hosts differ: compare paths.
    details = " | ".join(f"{c['type']} {c['path']} {c['detail']}" for c in changes)
    assert "categories" in details and "price" in details, details
    approved = client.post(f"/api/changes/{report.json()['id']}/approve", headers=headers)
    assert approved.status_code == 200 and approved.json()["regenerated"], approved.text


def test_automation_waits_for_approval(client, project, captured):
    ident, headers = project
    nodes = [{"id": "a", "type": "extract"}, {"id": "b", "type": "approval"}, {"id": "c", "type": "openapi"}]
    edges = [{"source": "a", "target": "b"}, {"source": "b", "target": "c"}]
    flow = client.post(f"/api/projects/{ident}/automation", headers=headers,
                       json={"name": "docs", "nodes": nodes, "edges": edges}).json()
    run = client.post(f"/api/automation/{flow['id']}/run", headers=headers).json()

    def wait(status):
        for _ in range(100):
            current = client.get(f"/api/automation/runs/{run['id']}", headers=headers).json()
            if current["status"] == status:
                return current
            time.sleep(0.1)
        raise AssertionError(current)

    wait("waiting")
    client.post(f"/api/automation/runs/{run['id']}/decision", json={"approve": True}, headers=headers)
    wait("succeeded")
    loop = client.post(f"/api/projects/{ident}/automation", headers=headers,
                       json={"name": "loop", "nodes": nodes[:1], "edges": [{"source": "a", "target": "a"}]})
    assert loop.status_code == 400
    assert "TRACEFORGE_TOKEN" in client.get(f"/api/automation/{flow['id']}/script", headers=headers).text


def test_export_overview_and_github_approval(client, project, captured):
    ident, headers = project
    archive = zipfile.ZipFile(io.BytesIO(client.get(f"/api/projects/{ident}/export", headers=headers).content))
    assert {"openapi.yaml", "API.md", "traffic.redacted.har"} <= set(archive.namelist())
    assert all(DEMO_TOKEN.encode() not in archive.read(n) for n in archive.namelist())
    overview = client.get("/api/overview", headers=headers).json()
    assert overview["projects"] >= 1 and overview["endpoints"] >= 3 and overview["successful"] > 0
    preview = client.get(f"/api/projects/{ident}/github/preview", headers=headers).json()
    assert preview["files"] and preview["problems"] == [], preview["problems"]
    refused = client.post(f"/api/projects/{ident}/github/publish", json={"repo": "x"}, headers=headers)
    assert refused.status_code == 409
    assert client.get("/api/github/status", headers=headers).status_code == 200
