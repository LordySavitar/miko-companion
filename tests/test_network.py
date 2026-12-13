import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config as config_module
from app import main
from app.config import Settings
from app.network import COOKIE_NAME, NetworkManager


def _manager(tmp_path, **overrides):
    settings = Settings()
    settings.network.enabled = True
    settings.network.allowed_hosts = ["testserver"]
    for key, value in overrides.items():
        setattr(settings.network, key, value)
    return NetworkManager(settings, state_file=tmp_path / "network.json")


def test_pairing_cookie_and_revoke(tmp_path):
    manager = _manager(tmp_path)
    pairing = manager.start_pairing()
    assert len(pairing["code"]) == 6
    assert pairing["token"]

    result, error, status = manager.pair(
        code=pairing["code"], name="Celular", client_host="192.168.0.50"
    )
    assert status == 200 and error == {}
    assert result is not None
    device = result["device"]
    assert manager.valid_cookie(result["cookie"])["id"] == device["id"]
    assert manager.devices()[0]["name"] == "Celular"

    assert manager.revoke(device["id"]) is True
    assert manager.valid_cookie(result["cookie"]) is None
    assert manager.devices() == []


def test_pairing_rejects_wrong_and_expired_code(tmp_path):
    manager = _manager(tmp_path)
    pairing = manager.start_pairing()
    result, error, status = manager.pair(code="000000", client_host="192.168.0.50")
    assert result is None and status == 401
    assert "inválido" in error["detail"]

    manager._pairing.expires_at = time.monotonic() - 1
    result, error, status = manager.pair(code=pairing["code"], client_host="192.168.0.50")
    assert result is None and status == 400
    assert "expirou" in error["detail"]


def test_pairing_rate_limit(tmp_path):
    manager = _manager(tmp_path, pairing_attempts=2, pairing_window=300)
    manager.start_pairing()
    for _ in range(2):
        manager.pair(code="000000", client_host="192.168.0.50")
    result, error, status = manager.pair(code="000000", client_host="192.168.0.50")
    assert result is None and status == 429
    assert error["retry_after"] >= 1


def test_host_and_origin_validation(tmp_path):
    manager = _manager(tmp_path)
    assert manager.host_allowed("localhost")
    assert manager.host_allowed("192.168.0.50")
    assert manager.host_allowed("miko.local")
    assert not manager.host_allowed("evil.example.com")
    assert manager.origin_allowed("http://192.168.0.50:8780")
    assert not manager.origin_allowed("https://evil.example.com:8780")
    assert not manager.origin_allowed("http://192.168.0.50:9999")


def test_qr_svg(tmp_path):
    pytest.importorskip("segno")
    manager = _manager(tmp_path)
    manager.start_pairing()
    svg = manager.qr_svg()
    assert svg.startswith(b"<?xml")
    assert b"<svg" in svg


def test_urls_use_ip_only(tmp_path):
    manager = _manager(tmp_path, hostname="miko.local")
    manager._ip_cache = (time.monotonic(), "192.168.0.50")
    assert manager.urls() == ["http://192.168.0.50:8780"]
    assert manager.host_allowed("miko.local")


def test_urls_prefer_mdns_hostname(tmp_path):
    manager = _manager(tmp_path, hostname="miko.local")
    manager._ip_cache = (time.monotonic(), "192.168.0.50")
    manager.mdns_active = True
    assert manager.urls() == [
        "http://miko.local:8780",
        "http://192.168.0.50:8780",
    ]


def test_revoke_all_invalidates_cookies(tmp_path):
    manager = _manager(tmp_path)
    pairing = manager.start_pairing()
    result, _, status = manager.pair(
        code=pairing["code"], name="Celular", client_host="192.168.0.50"
    )
    assert status == 200 and result is not None
    assert manager.valid_cookie(result["cookie"]) is not None

    manager.revoke_all()

    assert manager.devices() == []
    assert manager.valid_cookie(result["cookie"]) is None


def test_api_requires_pairing_and_revocation(monkeypatch, tmp_path):
    settings = main.settings
    monkeypatch.setattr(settings.network, "enabled", True)
    monkeypatch.setattr(settings.network, "https", False)
    monkeypatch.setattr(settings.network, "allowed_hosts", ["testserver"])
    manager = NetworkManager(settings, state_file=tmp_path / "network.json")
    monkeypatch.setattr(main, "network", manager)

    with TestClient(main.app) as client:
        status = client.get("/api/auth/status").json()
        assert status["required"] is True
        assert status["paired"] is False

        assert client.get("/api/config").status_code == 401
        assert client.post("/api/network/pairing").status_code == 401
        assert client.post("/api/network/config", json={"enabled": True}).status_code == 401
        assert client.get("/api/config", headers={"host": "evil.example.com"}).status_code == 400

        pairing = manager.start_pairing()
        response = client.post(
            "/api/auth/pair",
            json={"code": pairing["code"], "name": "Teste"},
        )
        assert response.status_code == 200
        assert response.json()["device"]["name"] == "Teste"
        assert COOKIE_NAME in client.cookies

        assert client.get("/api/config").status_code == 200
        assert client.post("/api/network/pairing").status_code == 403
        assert client.post("/api/network/config", json={"enabled": True}).status_code == 403
        info = client.get("/api/network").json()
        assert info["devices"][0]["name"] == "Teste"

        device_id = info["devices"][0]["id"]
        assert client.delete(f"/api/network/devices/{device_id}").status_code == 403
        assert manager.revoke(device_id) is True
        assert client.get("/api/config").status_code == 401


def test_websocket_requires_pairing(tmp_path):
    manager = _manager(tmp_path)
    ws = SimpleNamespace(
        headers={"host": "192.168.0.11:8780", "origin": "http://192.168.0.11:8780"},
        cookies={},
        client=SimpleNamespace(host="192.168.0.50"),
    )
    assert manager.check_ws(ws) is False

    pairing = manager.start_pairing()
    result, _, status = manager.pair(
        code=pairing["code"], name="Celular", client_host="192.168.0.50"
    )
    assert status == 200 and result is not None
    ws.cookies = {COOKIE_NAME: result["cookie"]}
    assert manager.check_ws(ws) is True

    ws.headers["origin"] = "https://evil.example.com"
    assert manager.check_ws(ws) is False


def test_save_network_config(monkeypatch, tmp_path):
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(config_module, "SETTINGS_FILE", settings_file)
    settings = Settings()
    settings.save_network(
        enabled=True,
        https=True,
        certfile="data/certs/miko.pem",
        keyfile="data/certs/miko-key.pem",
        hostname="miko.local",
        allowed_hosts=["miko.home"],
    )
    data = json.loads(settings_file.read_text(encoding="utf-8"))
    assert data["network"]["enabled"] is True
    assert data["network"]["https"] is True
    assert data["network"]["allowed_hosts"] == ["miko.home"]
    assert settings.bind_host == "0.0.0.0"
