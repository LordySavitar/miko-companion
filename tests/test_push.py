import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main
from app.push import NotificationStore, PushService


def _subscription(endpoint="https://push.example/abc", p256dh="key1", auth="auth1"):
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}


def test_push_keys_and_subscriptions(tmp_path):
    service = PushService(tmp_path / "subs.json", tmp_path / "vapid.pem")
    assert service.available() is True
    described = service.describe()
    assert described["available"] is True
    assert described["subscriptions"] == 0
    assert len(described["public_key"]) >= 80
    assert (tmp_path / "vapid.pem").is_file()

    device = service.subscribe(_subscription(), "Mozilla/5.0 (iPhone) Chrome/120")
    assert device["label"] == "iPhone · Chrome"
    again = service.subscribe(_subscription(p256dh="key2"), "Android Chrome")
    assert again["id"] == device["id"]
    assert len(service.describe()["devices"]) == 1
    assert service.describe()["devices"][0]["user_agent"] == "Android Chrome"

    with pytest.raises(ValueError):
        service.subscribe({"endpoint": "http://inseguro", "keys": {"p256dh": "a", "auth": "b"}})
    with pytest.raises(ValueError):
        service.subscribe({"endpoint": "https://ok.example", "keys": {}})

    reloaded = PushService(tmp_path / "subs.json", tmp_path / "vapid.pem")
    assert reloaded.describe()["subscriptions"] == 1
    assert reloaded.remove(device["id"]) is True
    assert reloaded.remove(device["id"]) is False
    service.subscribe(_subscription())
    assert service.unsubscribe("https://push.example/abc") is True
    assert service.describe()["subscriptions"] == 0


def test_push_send_notify_and_gone_cleanup(tmp_path):
    service = PushService(tmp_path / "subs.json", tmp_path / "vapid.pem")
    service.subscribe(_subscription())
    service.subscribe(_subscription("https://push.example/other", p256dh="k3", auth="a3"))
    delivered = []
    gone = {"https://push.example/other"}

    def fake_deliver(subscription, data, ttl):
        delivered.append((subscription["endpoint"], data, ttl))
        if subscription["endpoint"] in gone:
            raise _GoneError()

    service._deliver = fake_deliver
    result = service.notify("Miko", "  lembrete   de água  ", kind="routine", tag="routine-1")
    assert result["sent"] == 1
    assert result["failed"] == 1
    assert result["removed"] == 1
    assert len(delivered) == 2
    assert "lembrete de água" in delivered[0][1]
    assert service.describe()["subscriptions"] == 1
    status = service.describe()["devices"][0]
    assert status["last_ok"] > 0

    service._deliver = lambda subscription, data, ttl: None
    tested = service.test()
    assert tested["sent"] == 1


class _GoneError(Exception):
    response = SimpleNamespace(status_code=410)


def test_push_no_subscriptions_and_test_empty(tmp_path, monkeypatch):
    missing = PushService(tmp_path / "subs.json", tmp_path / "vapid.pem")
    monkeypatch.setattr(missing, "reason_unavailable", lambda: "sem pywebpush")
    result = missing.notify("Miko", "oi")
    assert result == {"sent": 0, "failed": 0, "removed": 0, "errors": []}
    empty = PushService(tmp_path / "empty.json", tmp_path / "vapid.pem")
    assert empty.test()["sent"] == 0
    assert "Nenhum aparelho" in empty.test()["errors"][0]


def test_notification_store_history_outbox_and_persistence(tmp_path):
    store = NotificationStore(tmp_path / "notes.json")
    ws = store.record("Rotina", "beber água", kind="routine", via="ws", ws_delivered=True)
    pushed = store.record("Miko", "como foi a reunião?", kind="proactive", via="push", ws_delivered=False)
    assert ws["id"] and pushed["id"]
    assert store.pending_count() == 1
    assert [item["id"] for item in store.pending_ws()] == [pushed["id"]]
    assert store.ack_ws([pushed["id"]]) == 1
    assert store.pending_count() == 0
    recent = store.recent(limit=5)
    assert recent[0]["id"] == pushed["id"]
    assert recent[1]["id"] == ws["id"]

    reloaded = NotificationStore(tmp_path / "notes.json")
    assert len(reloaded.recent(limit=10)) == 2


def test_push_api_and_status(monkeypatch, tmp_path):
    service = PushService(tmp_path / "subs.json", tmp_path / "vapid.pem")
    monkeypatch.setattr(main, "push_service", service)
    sent = []
    service._deliver = lambda subscription, data, ttl: sent.append(data)

    with TestClient(main.app) as client:
        status = client.get("/api/push/status")
        assert status.status_code == 200
        body = status.json()
        assert body["available"] is True
        assert body["public_key"]
        assert body["subscriptions"] == 0

        bad = client.post(
            "/api/push/subscribe",
            json={"subscription": {"endpoint": "http://x", "keys": {}}},
        )
        assert bad.status_code == 400

        subscribed = client.post(
            "/api/push/subscribe",
            json={
                "subscription": _subscription(),
                "user_agent": "Mozilla/5.0 (Linux; Android 14) Chrome/120",
            },
        )
        assert subscribed.status_code == 200, subscribed.text
        assert subscribed.json()["subscriptions"] == 1
        device_id = subscribed.json()["device"]["id"]

        tested = client.post("/api/push/test")
        assert tested.status_code == 200
        payload = tested.json()
        assert payload["ok"] is True
        assert payload["result"]["sent"] == 1
        assert len(sent) == 1
        assert "Notificações ativadas" in sent[0]

        unsubscribed = client.post(
            "/api/push/unsubscribe", json={"endpoint": "https://push.example/abc"}
        )
        assert unsubscribed.status_code == 200
        assert unsubscribed.json()["subscriptions"] == 0

        # reinscreve para testar a remoção por id
        again = client.post(
            "/api/push/subscribe", json={"subscription": _subscription()}
        )
        new_id = again.json()["device"]["id"]
        removed = client.delete(f"/api/push/subscriptions/{new_id}")
        assert removed.status_code == 200
        assert removed.json()["subscriptions"] == 0
        missing = client.delete(f"/api/push/subscriptions/{new_id}")
        assert missing.status_code == 404
        assert device_id


def test_deliver_notification_uses_push_when_no_ws(monkeypatch, tmp_path):
    from app.push import NotificationStore

    class FakePush:
        def __init__(self):
            self.calls = []

        def notify(self, title, body, **kwargs):
            self.calls.append((title, body, kwargs))
            return {"sent": 1, "failed": 0, "removed": 0, "errors": []}

    class Conn:
        def __init__(self):
            self.received = []

        async def notify(self, text, label=""):
            self.received.append((text, label))

    fake_push = FakePush()
    store = NotificationStore(tmp_path / "notifs.json")
    monkeypatch.setattr(main, "push_service", fake_push)
    monkeypatch.setattr(main, "notification_store", store)
    monkeypatch.setattr(main, "CONNECTIONS", set())

    assert asyncio.run(
        main._deliver_notification(
            "Diário: água", "beber água", kind="routine", tag="routine-1", conn_label="Diário: água"
        )
    ) is True
    assert fake_push.calls and fake_push.calls[0][0] == "Diário: água"
    assert store.pending_count() == 1
    assert store.recent(1)[0]["via"] == "push"

    conn = Conn()
    monkeypatch.setattr(main, "CONNECTIONS", {conn})
    assert asyncio.run(
        main._deliver_notification("Diário: água", "beber água", kind="routine")
    ) is True
    assert conn.received == [("beber água", "")]
    assert store.recent(1)[0]["via"] == "ws"


def test_push_unavailable_reports_reason(tmp_path, monkeypatch):
    service = PushService(tmp_path / "subs.json", tmp_path / "vapid.pem")
    monkeypatch.setattr(service, "reason_unavailable", lambda: "pywebpush ausente")
    monkeypatch.setattr(main, "push_service", service)
    with TestClient(main.app) as client:
        status = client.get("/api/push/status").json()
        assert status["available"] is False
        assert "pywebpush" in status["reason"]
        bad = client.post("/api/push/subscribe", json={"subscription": _subscription()})
        assert bad.status_code == 400
        tested = client.post("/api/push/test")
        assert tested.status_code == 400
