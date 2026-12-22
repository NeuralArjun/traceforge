"""Isolated settings for every test run, plus the sample shop served on real ports."""

import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


SHOP_PORT, SHOP_V2_PORT = _free_port(), _free_port()
TMP = Path(tempfile.mkdtemp(prefix="traceforge-test-"))
os.environ.update({
    "TRACEFORGE_DATA_DIR": str(TMP / "data"),
    "TRACEFORGE_GENERATED_DIR": str(TMP / "generated"),
    "TRACEFORGE_DATABASE_URL": "",
    "TRACEFORGE_USE_KEYRING": "false",
    "TRACEFORGE_SECRET_KEY": "",
    "TRACEFORGE_LOCAL_ONLY": "false",
    "TRACEFORGE_LOCAL_TARGETS": f"127.0.0.1:{SHOP_PORT},127.0.0.1:{SHOP_V2_PORT}",
    "ANTHROPIC_API_KEY": "",
})


@pytest.fixture(scope="session")
def shop():
    """Base URLs of the original and the changed sample shop."""
    import uvicorn
    from sample_site import create_app

    servers = []
    for port, v2 in ((SHOP_PORT, False), (SHOP_V2_PORT, True)):
        server = uvicorn.Server(uvicorn.Config(create_app(v2), host="127.0.0.1", port=port, log_level="error"))
        threading.Thread(target=server.run, daemon=True).start()
        servers.append(server)
    deadline = time.time() + 15
    while not all(s.started for s in servers):
        if time.time() > deadline:
            raise RuntimeError("sample shop did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{SHOP_PORT}", f"http://127.0.0.1:{SHOP_V2_PORT}"
    for server in servers:
        server.should_exit = True


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def register(client, email: str) -> dict:
    """Create an account and return bearer headers."""
    reply = client.post("/api/auth/register", json={"email": email, "password": "test-only-password-1"})
    assert reply.status_code == 201, reply.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {reply.json()['token']}"}
