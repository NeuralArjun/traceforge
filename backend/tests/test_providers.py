"""Claude, Ollama and OSV against local mock servers; the live browser socket and AI-assisted steps."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import SHOP_PORT, register
from pydantic import SecretStr

from app.core.config import get_settings

SEEN: list[dict] = []
REPLY = {"text": "Hello from the mock"}


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body: bytes, content_type: str = "application/json"):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(json.dumps({"models": [{"name": "mock-llama"}]}).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append({"path": self.path, "body": body, "headers": {k.lower(): v for k, v in self.headers.items()}})
        if self.path.startswith("/api/chat"):
            return self._send(json.dumps({"message": {"content": REPLY["text"]}, "model": "mock-llama",
                                          "prompt_eval_count": 11, "eval_count": 5}).encode())
        if self.path.startswith("/v1/querybatch"):
            results = [{"vulns": [{"id": "GHSA-mock"}]}] + [{}] * (len(body["queries"]) - 1)
            return self._send(json.dumps({"results": results}).encode())
        message = {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                   "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 9, "output_tokens": 1}}
        events = [
            ("message_start", {"message": message}),
            ("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
            ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": REPLY["text"]}}),
            ("content_block_stop", {"index": 0}),
            ("message_delta", {"delta": {"stop_reason": "end_turn", "stop_sequence": None},
                               "usage": {"output_tokens": 4}}),
            ("message_stop", {}),
        ]
        stream = "".join(f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n" for name, data in events)
        self._send(stream.encode(), "text/event-stream")


@pytest.fixture(scope="module")
def mock():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Mock)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    settings = get_settings()
    saved = settings.anthropic_base_url, settings.ollama_url, settings.osv_url, settings.anthropic_api_key
    settings.anthropic_base_url, settings.ollama_url, settings.osv_url = url, url, url
    settings.anthropic_api_key = SecretStr("test-key-for-mock")
    yield url
    settings.anthropic_base_url, settings.ollama_url, settings.osv_url, settings.anthropic_api_key = saved
    server.shutdown()


@pytest.fixture(scope="module")
def account(client, shop, mock):
    headers = register(client, "ai@example.test")
    project = client.post("/api/projects", json={"name": "AI"}, headers=headers).json()["id"]
    client.post(f"/api/projects/{project}/domains",
                json={"hostname": "127.0.0.1", "port": SHOP_PORT, "attested": True}, headers=headers)
    return project, headers


def ask(client, account, provider, message="Explain the API"):
    project, headers = account
    return client.post(f"/api/projects/{project}/ai/chat",
                       json={"message": message, "provider": provider}, headers=headers)


def test_claude_provider_request_shape_and_usage(client, account):
    SEEN.clear()
    reply = ask(client, account, "claude", "my token is ghp_" + "a" * 36)
    assert reply.status_code == 200, reply.text
    assert reply.json()["message"]["content"] == REPLY["text"]
    sent = SEEN[-1]
    assert sent["body"]["model"] == "claude-opus-5-6" and sent["body"]["stream"] is True
    assert sent["body"]["fallbacks"] == "default"
    assert sent["body"]["output_config"] == {"effort": "medium"}
    assert "server-side-fallback" in sent["headers"]["anthropic-beta"]
    assert "ghp_" not in json.dumps(sent["body"]), "credentials must be redacted before AI calls"
    usage = client.get(f"/api/projects/{account[0]}/ai/usage", headers=account[1]).json()
    assert usage[0]["input_tokens"] == 9 and usage[0]["output_tokens"] == 4


def test_ollama_provider_and_local_only(client, account):
    assert ask(client, account, "ollama").json()["model"] == "mock-llama"
    models = client.get("/api/ai/providers/ollama/models", headers=account[1]).json()
    assert models["models"] == ["mock-llama"]
    client.put("/api/settings", json={"local_only": True}, headers=account[1])
    blocked = ask(client, account, "claude")
    assert blocked.status_code == 502 and "Local-only" in blocked.text
    client.put("/api/settings", json={"local_only": False}, headers=account[1])


def test_settings_never_expose_keys(client, account):
    assert "test-key-for-mock" not in client.get("/api/settings", headers=account[1]).text


def test_dependency_scan(client, account):
    project, headers = account
    reply = client.post(f"/api/projects/{project}/security/dependencies", headers=headers,
                        json={"filename": "requirements.txt", "content": "requests==2.0.0\nflask==1.0\n"}).json()
    assert reply["checked"] == 2 and reply["findings"] == 1


def test_live_socket_and_approved_ai_step(client, account, shop):
    project, headers = account
    started = client.post(f"/api/projects/{project}/browser", json={"url": shop[0] + "/"}, headers=headers)
    assert started.status_code == 201, started.text
    session = started.json()["id"]
    token = headers["Authorization"].split()[1]
    try:
        with client.websocket_connect(f"/ws/browser/{session}?token={token}") as socket:
            assert socket.receive_json()["type"] == "frame"
            assert socket.receive_json()["type"] == "url"
        time.sleep(1)
        REPLY["text"] = json.dumps({"action": "navigate", "url": shop[0] + "/api/categories", "reason": "explore"})
        proposed = client.post(f"/api/browser/{session}/propose", headers=headers,
                               json={"objective": "find categories", "provider": "ollama"})
        assert proposed.status_code == 200, proposed.text
        step = proposed.json()["step"]
        assert step["action"] == "navigate"
        done = client.post(f"/api/browser/{session}/execute", headers=headers,
                           json={"action": "navigate", "url": step["url"]})
        assert done.status_code == 200, done.text
        outside = client.post(f"/api/browser/{session}/execute", headers=headers,
                              json={"action": "navigate", "url": "http://169.254.169.254/"})
        assert outside.status_code == 400, outside.text
    finally:
        REPLY["text"] = "Hello from the mock"
        client.delete(f"/api/browser/{session}", headers=headers)
