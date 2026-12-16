import asyncio
import json
import threading
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config as config_module
from app import main
from app.config import Settings
from app.gaming import GamingError, GamingService
from app.gaming.protocol import (
    clean_action_defs,
    clean_mode,
    clean_params,
    sanitize_json,
)
from app.tools import ToolContext, build_registry


def _enabled_settings() -> Settings:
    settings = Settings()
    settings.gaming.enabled = True
    settings.gaming.mode = "coach"
    return settings


def test_protocol_cleaning_and_limits():
    assert clean_mode("VIRTUAL_PLAYER") == "virtual_player"
    assert clean_mode("nada") == "coach"
    assert sanitize_json({"a": [1, 2, {"b": "x" * 50}]}, max_string=10) == {
        "a": [1, 2, {"b": "x" * 10}]
    }
    assert sanitize_json({"x": float("inf")}) == {"x": None}
    assert sanitize_json({"x": object()})["x"]
    assert clean_params(None) == {}
    with pytest.raises(TypeError):
        clean_params(["x"])
    with pytest.raises(ValueError):
        clean_params({f"k{index}": "y" * 400 for index in range(30)})
    actions = clean_action_defs(
        [{"id": "follow_player", "risk": "low", "description": "seguir"}, "stop"]
    )
    assert actions["follow_player"]["risk"] == "low"
    assert actions["stop"] == {"id": "stop", "risk": "low", "description": ""}
    with pytest.raises(ValueError):
        clean_action_defs([{"id": "Mau Id"}])
    with pytest.raises(ValueError):
        clean_action_defs([{"id": "x", "risk": "extremo"}])
    with pytest.raises(TypeError):
        clean_action_defs({"id": "x"})


def test_save_gaming_and_agent_permission(tmp_path, monkeypatch):
    target = tmp_path / "settings.json"
    target.write_text(json.dumps({"host": "127.0.0.1", "gaming": {"x": 1}}), encoding="utf-8")
    monkeypatch.setattr(config_module, "SETTINGS_FILE", target)
    settings = Settings()
    settings.save_gaming(
        enabled=True,
        mode="virtual_player",
        bridge_port=8899,
        max_actions_per_minute=20,
        confirmation_ttl=90,
    )
    raw = json.loads(target.read_text(encoding="utf-8"))
    assert raw["gaming"]["enabled"] is True
    assert raw["gaming"]["mode"] == "virtual_player"
    assert raw["gaming"]["bridge_port"] == 8899
    assert raw["gaming"]["max_actions_per_minute"] == 20
    assert raw["gaming"]["confirmation_ttl"] == 90
    assert raw["gaming"]["x"] == 1
    assert "token" not in json.dumps(raw["gaming"]).lower()
    with pytest.raises(ValueError):
        settings.save_gaming(mode="invalido")
    with pytest.raises(ValueError):
        settings.save_gaming(bridge_port=0)
    with pytest.raises(ValueError):
        settings.save_gaming(max_actions_per_minute=0)
    with pytest.raises(ValueError):
        settings.save_gaming(confirmation_ttl=5)
    cleaned = settings.save_agent_permissions(["read", "memory", "game", "home"])
    assert cleaned == ["read", "memory", "game", "home"]


def test_fake_game_modes_confirmation_and_audit(tmp_path):
    settings = _enabled_settings()
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    assert service.enabled is True
    snapshot = service.snapshot()
    assert snapshot["enabled"] is True
    assert snapshot["active"] is None
    assert "nenhum jogo conectado" in snapshot["message"].lower()

    with pytest.raises(GamingError):
        service.register({"client_id": "fake", "adapter": "x", "game": "x"})

    service.start_fake()
    snapshot = service.snapshot()
    active = snapshot["active"]
    assert active["id"] == "fake"
    assert active["kind"] == "fake"
    assert active["mode"] == "coach"
    actions = {item["id"]: item for item in active["actions"]}
    assert actions["follow_player"]["risk"] == "low"
    assert actions["place_block"]["risk"] == "high"
    assert "Coach" in service.state_summary()

    # coach: say (risk none) works, control action blocked
    said = service.request_action("say", {"text": "Bom dia!"})
    assert said.ok is True and said.status == "executed"
    assert "Bom dia!" in said.reply
    blocked = service.request_action("follow_player")
    assert blocked.ok is False and blocked.status == "rejected"
    assert "coach" in blocked.reply

    # copilot: control action needs confirmation
    service.set_mode(None, "copilot")
    pending = service.request_action("follow_player")
    assert pending.status == "needs_confirmation"
    assert pending.needs_confirmation is True and pending.pending_id
    assert len(service.snapshot()["pending"]) == 1
    cancelled = service.confirm(pending.pending_id, False)
    assert cancelled.status == "cancelled"
    assert service.snapshot()["pending"] == []
    pending = service.request_action("follow_player")
    done = service.confirm(pending.pending_id, True)
    assert done.ok is True and done.status == "executed"
    assert "seguindo" in done.reply.lower()

    # virtual player: low risk executes, high risk asks confirmation
    service.set_mode(None, "virtual_player")
    follow = service.request_action("follow_player")
    assert follow.ok is True and follow.status == "executed"
    used = service.request_action("use_item", {"item": "maçã"})
    assert used.ok is True
    assert "maçã" in used.reply
    missing = service.request_action("use_item", {"item": "diamante"})
    assert missing.status == "error"
    high = service.request_action("place_block", {"block": "tocha"})
    assert high.status == "needs_confirmation"
    confirmed = service.confirm(high.pending_id, True)
    assert confirmed.ok is True and confirmed.status == "executed"
    assert "tocha" in confirmed.reply
    assert service.request_action("say", {"text": ""}).status == "error"
    # emergency stop works even in narrator mode
    service.set_mode(None, "narrator")
    assert service.request_action("follow_player").status == "rejected"
    stopped = service.request_action("stop", confirmed=True)
    assert stopped.ok is True and stopped.status == "executed"
    # unknown action rejected
    assert service.request_action("voar").status == "rejected"

    snapshot = service.snapshot()
    assert snapshot["active"]["state"]["inventory"]
    assert snapshot["audit"]
    assert any(item["action"] == "mode" for item in snapshot["audit"])
    assert any(item["status"] == "pending" for item in snapshot["audit"])
    audit_lines = (tmp_path / "gaming" / "audit.jsonl").read_text(encoding="utf-8")
    assert "place_block" in audit_lines
    assert "Narrar" in service.state_summary()
    assert "Ações permitidas" in service.state_summary()
    service.stop_fake()
    assert service.snapshot()["active"] is None


def test_rate_limit_and_state_update_unknown_session(tmp_path):
    settings = _enabled_settings()
    settings.gaming.max_actions_per_minute = 2
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    service.start_fake()
    service.set_mode(None, "virtual_player")
    assert service.request_action("say", {"text": "1"}).ok is True
    assert service.request_action("say", {"text": "2"}).ok is True
    limited = service.request_action("say", {"text": "3"})
    assert limited.status == "rejected"
    assert "Limite" in limited.reply
    with pytest.raises(GamingError):
        service.update_state("nao-existe", {})
    with pytest.raises(GamingError):
        service.heartbeat("nao-existe")
    with pytest.raises(GamingError):
        service.add_events("nao-existe", [])


def test_chat_commands_and_confirmations(tmp_path):
    settings = _enabled_settings()
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    service.start_fake()
    assert service.handle("nada a ver") is None
    assert service.handle("miko, o que você acha disso?") is None

    blocked = service.handle("miko, me segue")
    assert blocked is not None and blocked.kind == "error"
    assert "coach" in blocked.reply

    said = service.handle("miko, fala que o café está pronto")
    assert said is not None and said.kind == "gaming"
    assert "café está pronto" in said.reply
    assert said.state is not None

    mode = service.handle("miko, modo jogador virtual")
    assert mode is not None and "Jogador virtual" in mode.reply
    followed = service.handle("miko, me segue")
    assert followed is not None and followed.kind == "gaming"
    assert "seguindo" in followed.reply.lower()

    status = service.handle("miko, status do jogo")
    assert status is not None and "Inventário" in status.reply

    attacked = service.handle("miko, ataca o zumbi")
    assert attacked is not None and attacked.kind == "gaming"
    assert "Zumbi" in attacked.reply

    pending = service.handle("miko, coloca tocha")
    assert pending is not None and pending.kind == "confirm"
    assert pending.needs_confirmation is True
    confirmed = service.handle("miko, confirma")
    assert confirmed is not None and confirmed.kind == "gaming"
    assert "tocha" in confirmed.reply

    pending = service.handle("miko, coloca tocha")
    assert pending is not None and pending.kind == "confirm"
    cancelled = service.handle("miko, cancela")
    assert cancelled is not None and cancelled.kind == "error"
    assert "cancelada" in cancelled.reply.lower()

    stopped = service.handle("miko, para")
    assert stopped is not None and "parou" in stopped.reply.lower()
    panic = service.panic()
    assert panic["ok"] is True
    assert service.snapshot()["pending"] == []


def _register_http_client(service: GamingService) -> tuple[httpx.Client, dict]:
    status = service.start_bridge(port=0)
    assert status["running"] is True
    assert status["port"] > 0
    client = httpx.Client(
        base_url=f"http://127.0.0.1:{status['port']}",
        timeout=5,
        trust_env=False,
        headers={"X-Miko-Token": service.token},
    )
    return client, status


def test_bridge_http_end_to_end(tmp_path):
    settings = _enabled_settings()
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    client, status = _register_http_client(service)
    try:
        # auth and local-only errors
        assert httpx.get(status["url"] + "/v1/health", timeout=5, trust_env=False).status_code == 401
        wrong = httpx.get(
            status["url"] + "/v1/health",
            headers={"X-Miko-Token": "errado"},
            timeout=5,
            trust_env=False,
        )
        assert wrong.status_code == 401
        assert client.get("/v1/health").json()["service"] == "miko-gaming"
        assert client.post("/v1/state", json={}).status_code == 400

        registered = client.post(
            "/v1/register",
            json={
                "client_id": "mc-1",
                "adapter": "minecraft-fabric",
                "version": "0.1.0",
                "game": "Minecraft Java",
                "actions": [
                    {"id": "say", "risk": "none"},
                    {"id": "follow_player", "risk": "low"},
                    {"id": "place_block", "risk": "high"},
                ],
            },
        )
        assert registered.status_code == 200
        assert registered.json()["session_id"] == "mc-1"
        assert registered.json()["mode"] == "coach"

        state = {
            "self": {"name": "Miko", "hp": 20, "food": 18, "following": True},
            "inventory": [{"name": "tocha", "count": 4}],
        }
        assert client.post("/v1/state", json={"client_id": "mc-1", "state": state}).status_code == 200
        events = client.post(
            "/v1/events",
            json={
                "client_id": "mc-1",
                "events": [{"type": "chat", "text": "oi", "data": {"x": 1}}],
            },
        )
        assert events.json()["added"] == 1
        snapshot = service.snapshot()
        assert snapshot["active"]["state"]["self"]["hp"] == 20
        assert snapshot["active"]["events"][0]["text"] == "oi"

        service.set_mode("mc-1", "virtual_player")
        queued = service.request_action("follow_player")
        assert queued.ok is True and queued.status == "queued"
        polled = client.get("/v1/commands", params={"client_id": "mc-1"}).json()
        assert len(polled["commands"]) == 1
        command = polled["commands"][0]
        assert command["action"] == "follow_player"
        assert client.get("/v1/commands", params={"client_id": "mc-1"}).json()["commands"] == []
        result = client.post(
            "/v1/result",
            json={
                "client_id": "mc-1",
                "command_id": command["id"],
                "ok": True,
                "detail": "seguindo",
                "state": {**state, "self": {**state["self"], "following": True}},
            },
        )
        assert result.status_code == 200 and result.json()["result_ok"] is True
        duplicate = client.post(
            "/v1/result",
            json={"client_id": "mc-1", "command_id": command["id"], "ok": True},
        )
        assert duplicate.status_code == 400
        assert any(item["status"] == "result" for item in service.snapshot()["audit"])

        pending = service.request_action("place_block", {"block": "tocha"})
        assert pending.status == "needs_confirmation"
        confirmed = service.confirm(pending.pending_id, True)
        assert confirmed.status == "queued"
        polled = client.get("/v1/commands", params={"client_id": "mc-1"}).json()
        assert polled["commands"][0]["action"] == "place_block"
        assert service.request_action("say", {"text": "oi"}).status == "queued"

        hb = client.post("/v1/heartbeat", json={"client_id": "mc-1"})
        assert hb.status_code == 200
        unregistered = client.post("/v1/unregister", json={"client_id": "mc-1"})
        assert unregistered.json()["removed"] is True
        assert service.snapshot()["sessions"] == []
    finally:
        client.close()
        service.close()
    assert service.snapshot()["bridge"]["running"] is False


def test_chat_mentions_enqueue_turns_and_prompt_block(tmp_path):
    settings = _enabled_settings()
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    registered = service.register(
        {
            "client_id": "mc-chat",
            "adapter": "minecraft-fabric",
            "version": "0.1.1",
            "game": "Minecraft Java",
            "actions": [
                {"id": "say", "risk": "none"},
                {"id": "follow_player", "risk": "low"},
            ],
        }
    )
    assert registered["mode"] == "coach"
    # structured mention event from the mod (new format)
    service.add_events(
        "mc-chat",
        [
            {
                "type": "chat_mention",
                "text": "<OMelisao>: Miko, me segue",
                "data": {
                    "sender": "OMelisao",
                    "message": "Miko, me segue",
                    "mention": True,
                },
            }
        ],
    )
    turns = service.pop_game_turns()
    assert len(turns) == 1
    assert turns[0]["session_id"] == "mc-chat"
    assert turns[0]["sender"] == "OMelisao"
    assert turns[0]["message"] == "Miko, me segue"
    assert service.pop_game_turns() == []
    # old format without data still detects mention by text
    service.add_events("mc-chat", [{"type": "chat", "text": "<OMelisao>: Miko?"}])
    turns = service.pop_game_turns()
    assert len(turns) == 1 and turns[0]["message"] == "Miko?"
    # non-mention and messages from Miko herself do not create turns
    service.add_events(
        "mc-chat",
        [
            {"type": "chat", "text": "<OMelisao>: vamos jogar", "data": {"sender": "OMelisao", "message": "vamos jogar", "mention": False}},
            {"type": "chat_mention", "text": "<Miko>: oi", "data": {"sender": "Miko", "message": "Miko, oi", "mention": True}},
        ],
    )
    assert service.pop_game_turns() == []
    # duplicate mention spam within cooldown is ignored
    event = {
        "type": "chat_mention",
        "data": {"sender": "OMelisao", "message": "Miko, vem aqui", "mention": True},
    }
    service.add_events("mc-chat", [event])
    service.add_events("mc-chat", [event])
    assert len(service.pop_game_turns()) == 1
    # narrator mode does not respond/act in game turns
    service.set_mode("mc-chat", "narrator")
    service.add_events(
        "mc-chat",
        [
            {
                "type": "chat_mention",
                "data": {"sender": "OMelisao", "message": "Miko, para?", "mention": True},
            }
        ],
    )
    assert service.pop_game_turns() == []
    service.set_mode("mc-chat", "coach")

    summary = service.state_summary("mc-chat")
    assert "Minecraft Java" in summary
    block = service.prompt_block()
    assert "Modo Gaming" in block
    assert "Minecraft Java" in block
    assert "permissão game" in block
    settings.agent.allowed_permissions = ["read", "memory", "game"]
    assert "estão liberadas" in service.prompt_block()
    assert service.handle("@miko, me segue") is not None
    outcome = service.snapshot()
    assert outcome["agent_permission"] is True
    assert outcome["pending_turns"] in (0, 1)


def test_game_turn_processor_answers_in_chat(tmp_path, monkeypatch):
    settings = _enabled_settings()
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    service.start_fake()
    service.set_mode(None, "virtual_player")
    monkeypatch.setattr(main, "gaming", service)
    monkeypatch.setattr(main.settings.gaming, "enabled", True)
    asyncio.run(
        main._process_game_turn(
            {"session_id": "fake", "sender": "OMelisao", "message": "Miko, me segue"}
        )
    )
    snapshot = service.snapshot()
    assert snapshot["active"]["state"]["self"]["following"] is True
    feed_texts = [item["text"] for item in snapshot["active"]["feed"]]
    assert any("seguindo" in text.lower() for text in feed_texts)
    assert any("Beleza, tô te seguindo!" in text for text in feed_texts)
    assert any(
        item["action"] == "say" and item["status"] == "executed"
        for item in snapshot["audit"]
    )

    async def fake_llm(session_id, sender, message):
        return "Consigo sim, " + sender + "!"

    monkeypatch.setattr(main, "_game_llm_reply", fake_llm)
    asyncio.run(
        main._process_game_turn(
            {"session_id": "fake", "sender": "OMelisao", "message": "Miko?"}
        )
    )
    feed_texts = [item["text"] for item in service.snapshot()["active"]["feed"]]
    assert any("Consigo sim, OMelisao!" in text for text in feed_texts)

    # say command from game chat is not echoed twice
    service.set_mode(None, "coach")
    asyncio.run(
        main._process_game_turn(
            {
                "session_id": "fake",
                "sender": "OMelisao",
                "message": "Miko, fala que chegou",
            }
        )
    )
    snapshot = service.snapshot()
    assert snapshot["active"]["state"]["chat"][-1] == "Miko: chegou"
    assert sum(
        1 for item in snapshot["active"]["feed"] if "Miko disse no jogo: “chegou”" in item["text"]
    ) == 1
    # mode change command works via game chat turn
    asyncio.run(
        main._process_game_turn(
            {
                "session_id": "fake",
                "sender": "OMelisao",
                "message": "Miko, modo jogador virtual",
            }
        )
    )
    assert service.snapshot()["active"]["mode"] == "virtual_player"


def test_unknown_session_bridge_error_and_token_rotation(tmp_path):
    settings = _enabled_settings()
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    client, _status = _register_http_client(service)
    token_before = service.token
    try:
        bad = client.post("/v1/state", json={"client_id": "fantasma", "state": {}})
        assert bad.status_code == 400
        assert "desconhecida" in bad.json()["error"].lower()
        rotated = service.rotate_token()
        assert rotated != token_before
        assert client.get("/v1/health").status_code == 401
        client.headers.update({"X-Miko-Token": rotated})
        assert client.get("/v1/health").status_code == 200
    finally:
        client.close()
        service.close()


def test_game_tools_respect_permission_and_mode(tmp_path):
    settings = _enabled_settings()
    settings.agent.allowed_permissions = ["read", "memory", "time", "routines"]
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    service.start_fake()
    registry = build_registry()
    ctx = ToolContext(settings, None, None, gaming=service)
    denied = asyncio.run(registry.execute("game_state", {}, ctx))
    assert denied.ok is False and denied.error == "permission_denied"
    settings.agent.allowed_permissions.append("game")
    state = asyncio.run(registry.execute("game_state", {}, ctx))
    assert state.ok is True
    assert "Mina de Teste" in state.summary
    assert "Inven" in state.summary or "Invent" in state.summary
    blocked = asyncio.run(
        registry.execute("game_action", {"action": "follow_player"}, ctx)
    )
    assert blocked.ok is False and blocked.error == "game_action_rejected"
    service.set_mode(None, "virtual_player")
    acted = asyncio.run(
        registry.execute("game_action", {"action": "follow_player"}, ctx)
    )
    assert acted.ok is True and "seguindo" in acted.summary.lower()
    said = asyncio.run(registry.execute("game_say", {"message": "Bora!"}, ctx))
    assert said.ok is True and "Bora!" in said.summary
    pending = asyncio.run(
        registry.execute(
            "game_action", {"action": "place_block", "params": {"block": "tocha"}}, ctx
        )
    )
    assert pending.ok is True
    assert pending.data["status"] == "needs_confirmation"
    assert pending.data["pending_id"]


def test_tts_endpoint_auth_and_wav(tmp_path):
    settings = _enabled_settings()
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    calls = []

    async def fake_tts(text):
        calls.append(text)
        return b"RIFFfake-wav", "audio/wav"

    service.set_tts(fake_tts, loop)
    client, status = _register_http_client(service)
    try:
        unauthenticated = httpx.post(
            status["url"] + "/v1/tts",
            json={"text": "Oi"},
            timeout=5,
            trust_env=False,
        )
        assert unauthenticated.status_code == 401
        response = client.post("/v1/tts", json={"text": "Oi, eu sou a Miko!"})
        assert response.status_code == 200
        assert response.content == b"RIFFfake-wav"
        assert response.headers["content-type"].startswith("audio/wav")
        assert calls[-1] == "Oi, eu sou a Miko!"
        empty = client.post("/v1/tts", json={"text": "  "})
        assert empty.status_code == 400

        async def mp3_tts(text):
            return b"ID3fake-mp3", "audio/mpeg"

        service.set_tts(mp3_tts, loop)
        unsupported = client.post("/v1/tts", json={"text": "Oi"})
        assert unsupported.status_code == 400
        assert "WAV" in unsupported.json()["error"]
        service.set_tts(None, None)
        unavailable = client.post("/v1/tts", json={"text": "Oi"})
        assert unavailable.status_code == 400
    finally:
        client.close()
        service.close()
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=3)
        loop.close()


def test_automation_chat_commands_and_summary(tmp_path):
    settings = _enabled_settings()
    service = GamingService(settings, data_dir=tmp_path / "gaming")
    actions = [
        {"id": "say", "risk": "none"},
        {"id": "tend_crops", "risk": "low"},
        {"id": "feed_animals", "risk": "low"},
        {"id": "manage_chests", "risk": "low"},
        {"id": "start_automation", "risk": "low"},
        {"id": "stop_automation", "risk": "low"},
    ]
    service.register(
        {
            "client_id": "mc-auto",
            "adapter": "minecraft-fabric",
            "version": "0.2.0",
            "game": "Minecraft Java",
            "actions": actions,
        }
    )
    service.set_mode("mc-auto", "virtual_player")
    for text, expected in (
        ("miko, cuida da plantação", "tend_crops"),
        ("miko, alimenta os animais", "feed_animals"),
        ("miko, organiza os baús", "manage_chests"),
        ("miko, modo cuidador", "start_automation"),
        ("miko, desliga a automação", "stop_automation"),
    ):
        result = service.handle(text)
        assert result is not None and result.kind == "gaming", text
        commands = service.pull_commands("mc-auto")
        assert commands[-1]["action"] == expected
    service.update_state(
        "mc-auto",
        {
            "self": {"name": "Miko", "hp": 20, "food": 18},
            "automation": {
                "enabled": True,
                "paused": False,
                "task": "crop",
                "chests": 2,
                "stats": {"crops": 4, "animals": 2, "deposited": 16},
            },
        },
    )
    summary = service.state_summary("mc-auto")
    assert "Automação: automação ligada" in summary
    assert "tarefa crop" in summary
    assert "2 baú(s)" in summary
    block = service.prompt_block()
    assert "Automação:" in block
    assert "tend_crops" in block


def test_gaming_api_routes_wiring(monkeypatch):
    calls = {}

    def outcome():
        return SimpleNamespace(
            ok=True,
            status="executed",
            reply="ok",
            to_dict=lambda: {"ok": True, "status": "executed", "reply": "ok"},
        )

    class FakeGaming:
        def snapshot(self):
            return {"enabled": True, "ok": True}

        def describe(self):
            return {"enabled": True}

        def sync_bridge(self):
            calls["sync"] = True

        def set_mode(self, session_id, mode):
            calls["mode"] = (session_id, mode)

        def select_session(self, session_id):
            calls["select"] = session_id

        def start_fake(self):
            calls["fake"] = "start"

        def stop_fake(self):
            calls["fake"] = "stop"

        def request_action(self, action, params, session_id=None, source="ui"):
            calls["action"] = (action, params, session_id, source)
            return outcome()

        def confirm(self, pending_id, accept):
            calls["confirm"] = (pending_id, accept)
            return outcome()

        def panic(self):
            calls["panic"] = True
            return {"ok": True, "message": "parei", "outcome": None}

        def rotate_token(self):
            calls["rotate"] = True
            return "novo"

    monkeypatch.setattr(main, "gaming", FakeGaming())

    def fake_save(**kwargs):
        calls["save"] = kwargs

    monkeypatch.setattr(main.settings, "save_gaming", fake_save)
    base_perms = list(main.settings.agent.allowed_permissions or [])

    def fake_save_perms(perms):
        calls["perms"] = list(perms)
        return list(perms)

    monkeypatch.setattr(main.settings, "save_agent_permissions", fake_save_perms)
    client = TestClient(main.app)
    assert client.get("/api/gaming").json()["enabled"] is True
    response = client.post(
        "/api/gaming/config",
        json={
            "enabled": True,
            "mode": "virtual_player",
            "bridge_port": 8899,
            "agent_permission": True,
        },
    )
    assert response.status_code == 200
    assert calls["save"]["mode"] == "virtual_player"
    assert calls["sync"] is True
    assert "game" in calls["perms"]
    assert set(base_perms).issubset(set(calls["perms"]))
    response = client.post("/api/gaming/config", json={"agent_permission": False})
    assert response.status_code == 200
    assert "game" not in calls["perms"]
    assert (set(base_perms) - {"game"}).issubset(set(calls["perms"]))
    assert client.post("/api/gaming/mode", json={"mode": "copilot"}).status_code == 200
    assert calls["mode"] == (None, "copilot")
    assert (
        client.post("/api/gaming/select", json={"session_id": "mc-1"}).status_code == 200
    )
    assert calls["select"] == "mc-1"
    assert client.post("/api/gaming/fake").status_code == 200
    assert calls["fake"] == "start"
    assert client.delete("/api/gaming/fake").status_code == 200
    assert calls["fake"] == "stop"
    response = client.post(
        "/api/gaming/action",
        json={"action": "follow_player", "params": {}, "session_id": "mc-1"},
    )
    assert response.status_code == 200
    assert calls["action"] == ("follow_player", {}, "mc-1", "ui")
    response = client.post(
        "/api/gaming/confirm", json={"pending_id": "p1", "accept": True}
    )
    assert response.status_code == 200 and calls["confirm"] == ("p1", True)
    assert client.post("/api/gaming/panic").json()["message"] == "parei"
    assert calls["panic"] is True
    assert client.post("/api/gaming/token/rotate").status_code == 200
    assert calls["rotate"] is True

    def bad_save(**kwargs):
        raise ValueError("porta inválida")

    monkeypatch.setattr(main.settings, "save_gaming", bad_save)
    assert client.post("/api/gaming/config", json={"bridge_port": 0}).status_code == 400
