"""The mandatory safety rules: SSRF, rebinding, redaction, ownership, approval and sandboxing."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from conftest import SHOP_PORT, register

from app.security import netguard, redact, sandbox
from app.security.netguard import BlockedTarget
from app.security.proxy import EgressProxy


def domain(host, port=0, attested=True):
    return SimpleNamespace(hostname=host, port=port, attested=attested)


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "172.16.3.4", "192.168.1.1", "169.254.169.254", "100.100.100.200",
    "0.0.0.0", "::1", "fd00:ec2::254", "fe80::1", "::ffff:127.0.0.1", "64:ff9b::a9fe:a9fe", "224.0.0.1",
])
def test_internal_and_metadata_addresses_are_blocked(address):
    with pytest.raises(BlockedTarget):
        netguard.check_address(address, "victim.example", 80)


def test_public_address_is_allowed():
    netguard.check_address("93.184.216.34", "example.com", 443)


def test_dns_rebinding_to_private_address_is_blocked(monkeypatch):
    def fake(host, port, *args, **kwargs):
        return [(2, 1, 6, "", ("93.184.216.34", port)), (2, 1, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(netguard.socket, "getaddrinfo", fake)
    with pytest.raises(BlockedTarget):
        asyncio.run(netguard.resolve_checked("rebind.example", 80))


def test_authorization_requires_attestation_and_port():
    domains = [domain("*.example.com"), domain("api.test", 8080), domain("no.example", attested=False)]
    assert netguard.is_authorized("a.example.com", 443, domains)
    assert not netguard.is_authorized("example.com.attacker.net", 443, domains)
    assert not netguard.is_authorized("a.example.com", 8443, domains)
    assert netguard.is_authorized("api.test", 8080, domains)
    assert not netguard.is_authorized("no.example", 443, domains)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com", "http://user:pw@example.com/"])
def test_unsafe_urls_are_rejected(url):
    with pytest.raises(BlockedTarget):
        netguard.require_authorized(url, [domain("example.com")])


def test_redirect_to_unauthorized_host_is_not_followed(monkeypatch):
    async def resolve(host, port):
        return "93.184.216.34"

    monkeypatch.setattr(netguard, "resolve_checked", resolve)
    real = httpx.AsyncClient

    def fake_client(**kwargs):
        handler = lambda request: httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})
        return real(transport=httpx.MockTransport(handler), follow_redirects=False)

    monkeypatch.setattr(netguard.httpx, "AsyncClient", fake_client)
    with pytest.raises(BlockedTarget):
        asyncio.run(netguard.safe_request("GET", "http://example.com/", [domain("example.com")]))


def test_proxy_refuses_private_targets():
    async def run():
        proxy = EgressProxy()
        address = await proxy.start()
        try:
            async with httpx.AsyncClient(proxy=address, trust_env=False) as client:
                reply = await client.get("http://169.254.169.254/latest/meta-data")
                assert reply.status_code >= 400
        finally:
            await proxy.stop()

    asyncio.run(run())


def test_redaction_removes_credentials():
    secrets = ["sk-ant-api03-" + "a" * 40, "ghp_" + "b" * 36, "hunter2hunter2", "s3cr3t-session-value"]
    text = redact.redact_body(
        f'{{"api_key":"{secrets[0]}","note":"token {secrets[1]}","password":"{secrets[2]}","page":2}}',
        "application/json")
    headers = redact.redact_headers({"Authorization": f"Bearer {secrets[3]}", "Cookie": f"sid={secrets[3]}"})
    url = redact.redact_url(f"https://x.example/a?access_token={secrets[3]}&page=1")
    combined = f"{text}{headers}{url}"
    assert not any(s in combined for s in secrets)
    assert "page=1" in url and '"page": 2' in text.replace('":2', '": 2')


def test_text_sent_to_ai_has_no_email():
    assert "person@example.com" not in redact.redact_for_ai("contact person@example.com")


def test_sandbox_command_is_locked_down(tmp_path):
    command = sandbox.command(tmp_path, "python", False, "x")
    assert command[command.index("--network") + 1] == "none"
    for flag in ("--read-only", "--memory", "--cpus", "--pids-limit", "--cap-drop"):
        assert flag in command


def test_sandbox_never_falls_back_to_the_host(monkeypatch, tmp_path):
    monkeypatch.setattr(sandbox.shutil, "which", lambda _: None)
    result = asyncio.run(sandbox.run_tests(tmp_path, "python"))
    assert result["ran"] is False and result["passed"] is False


def test_api_requires_sign_in_csrf_header_and_ownership(client):
    assert client.get("/api/projects").status_code == 401
    alice, bob = register(client, "alice@example.test"), register(client, "bob@example.test")
    project = client.post("/api/projects", json={"name": "Private"}, headers=alice).json()["id"]
    for path in ("", "/domains", "/endpoints", "/requests", "/export", "/security/findings", "/sdks", "/variables"):
        assert client.get(f"/api/projects/{project}{path}", headers=bob).status_code == 404, path
    # Cookie-authenticated writes need the custom header (CSRF).
    token = alice["Authorization"].split()[1]
    client.cookies.set("traceforge_session", token)
    assert client.post("/api/projects", json={"name": "x"}).status_code == 403
    assert client.post("/api/projects", json={"name": "x"}, headers={"x-traceforge": "1"}).status_code == 201
    client.cookies.clear()


def test_unauthorized_domain_and_destructive_requests(client, shop):
    headers = register(client, "carol@example.test")
    project = client.post("/api/projects", json={"name": "Guard"}, headers=headers).json()["id"]
    send = f"/api/projects/{project}/playground/send"
    blocked = client.post(send, json={"request": {"method": "GET", "url": f"{shop[0]}/api/products"}}, headers=headers)
    assert blocked.status_code == 400 and "authorized" in blocked.text.lower()
    unattested = client.post(f"/api/projects/{project}/domains",
                             json={"hostname": "127.0.0.1", "attested": False}, headers=headers)
    assert unattested.status_code == 400
    client.post(f"/api/projects/{project}/domains",
                json={"hostname": "127.0.0.1", "port": SHOP_PORT, "attested": True}, headers=headers)
    delete = client.post(send, json={"request": {"method": "DELETE", "url": f"{shop[0]}/api/cart/1"}}, headers=headers)
    assert delete.status_code == 409
    audit = [e["action"] for e in client.get("/api/audit", headers=headers).json()]
    assert "domain.authorize" in audit


def test_login_is_rate_limited(client):
    register(client, "dave@example.test")
    body = {"email": "dave@example.test", "password": "wrong-password-value"}
    codes = [client.post("/api/auth/login", json=body).status_code for _ in range(10)]
    assert codes[0] == 401 and codes[-1] == 429
