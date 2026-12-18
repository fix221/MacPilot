"""HTTP API contract tests using FastAPI's TestClient.

Endpoints that open native macOS dialogs (``/pick``) are intentionally not
called: they would block on a real Finder window.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import main as main_module


@pytest.fixture()
def client():
    with TestClient(main_module.app) as test_client:
        yield test_client


def test_index_serves_the_app_shell(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "MacPilot" in response.text


def test_health(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert "platform" in body


def test_metrics_endpoint_returns_service_payload(client, monkeypatch):
    fake = {"cpu_percent": 42.0, "memory": {"percent": 50.0}}
    monkeypatch.setattr(main_module, "metrics", lambda: fake)
    assert client.get("/api/metrics").json() == fake


def test_info_endpoint_returns_service_payload(client, monkeypatch):
    fake = {"hostname": "test-mac", "macos_version": "14.0"}
    monkeypatch.setattr(main_module, "system_info", lambda: fake)
    assert client.get("/api/info").json() == fake


def test_config_endpoint_exposes_the_two_public_fields(client):
    body = client.get("/api/config").json()
    assert set(body) == {"model_dirs", "llama_server_path"}


def test_add_model_dir_validation_error_is_400(client):
    response = client.post("/api/model-dirs", json={"path": "relative/path"})
    assert response.status_code == 400
    assert "absolute path" in response.json()["detail"]


def test_add_model_dir_rejects_empty_body(client):
    assert client.post("/api/model-dirs", json={"path": ""}).status_code == 422


def test_add_and_delete_model_dir(client, tmp_path, monkeypatch):
    # tmp_path is under /private/var, blocked by the real path guard.
    monkeypatch.setattr(main_module.model_service, "_is_forbidden", lambda path: False)
    target = tmp_path / "Models"
    target.mkdir()
    resolved = str(target.resolve())

    added = client.post("/api/model-dirs", json={"path": str(target)})
    assert added.status_code == 200
    assert resolved in added.json()["model_dirs"]

    removed = client.request("DELETE", "/api/model-dirs", json={"path": str(target)})
    assert removed.status_code == 200
    assert resolved not in removed.json()["model_dirs"]


def test_delete_model_dir_rejects_unknown_path(client, tmp_path):
    response = client.request("DELETE", "/api/model-dirs", json={"path": str(tmp_path / "x")})
    assert response.status_code == 400


def test_models_endpoint_wraps_list(client, monkeypatch):
    monkeypatch.setattr(
        main_module.model_service, "scan_models",
        lambda: [{"name": "m.gguf", "path": "/m/m.gguf", "size_bytes": 1}],
    )
    body = client.get("/api/models").json()
    assert body["models"][0]["name"] == "m.gguf"


def test_llama_server_status_when_stopped(client):
    body = client.get("/api/llama-server/status").json()
    assert body["running"] is False
    assert "llama_server_path" in body


def test_llama_server_start_rejects_bad_context_size(client, monkeypatch, tmp_path):
    model = tmp_path / "tiny.gguf"
    model.write_bytes(b"gguf")
    resolved = str(model.resolve())
    monkeypatch.setattr(
        main_module.model_service, "scan_models",
        lambda: [{"name": "tiny.gguf", "path": resolved, "size_bytes": 4}],
    )

    response = client.post(
        "/api/llama-server/start",
        json={"model_path": str(model), "context_size": 1234, "port": 8080},
    )
    assert response.status_code == 400
    assert "Context size" in response.json()["detail"]


def test_llama_server_stop_without_process_is_ok(client):
    assert client.post("/api/llama-server/stop").json()["stopped"] is True


def test_dns_resolves_localhost(client):
    response = client.post("/api/network/dns", json={"host": "localhost"})
    assert response.status_code == 200
    body = response.json()
    assert body["host"] == "localhost"
    assert isinstance(body["addresses"], list) and body["addresses"]


@pytest.mark.parametrize("host", ["a b", "example.com/path", "back\\slash"])
def test_dns_rejects_invalid_host(client, host):
    assert client.post("/api/network/dns", json={"host": host}).status_code == 400


@pytest.mark.parametrize("host", ["-oops", "example.com/path", "a b"])
def test_ping_rejects_dangerous_host_input(client, host):
    assert client.post("/api/network/ping", json={"host": host}).status_code == 400
