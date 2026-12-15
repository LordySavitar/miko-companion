import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings
from app.home import HomeService, Registry
from app.home.adapters import AdapterError
from app.home.adapters.firetv import FireTVAdapter
from app.home.intents import parse
from app.home.registry import Device
from app.tools import ToolContext, build_registry


def _default_shell(command: str) -> str:
    if "dumpsys activity activities" in command:
        return (
            "mResumedActivity: ActivityRecord{abc u0 "
            "com.amazon.firebat/.MainActivity t1}"
        )
    if "getprop ro.product.model" in command:
        return "AFTMM\n"
    if command.startswith("echo "):
        return command[5:]
    if "monkey" in command:
        return "Events injected: 1"
    return ""


@pytest.fixture
def fake_adb(monkeypatch, tmp_path):
    state = SimpleNamespace(
        transports=[],
        devices=[],
        commands=[],
        connect_result=True,
        connect_error=None,
        keygen_called=0,
        shell_handler=_default_shell,
    )

    class FakeTransport:
        def __init__(self, host, port):
            self.host = host
            self.port = port
            state.transports.append(self)

    class FakeAdbDevice:
        def __init__(self, transport):
            self.transport = transport
            self.commands = []
            self.closed = False
            self.connect_kwargs = None
            state.devices.append(self)

        def connect(self, rsa_keys=None, **kwargs):
            self.connect_kwargs = kwargs
            if state.connect_error is not None:
                raise state.connect_error
            return state.connect_result

        def shell(self, command, **kwargs):
            self.commands.append(command)
            state.commands.append(command)
            return state.shell_handler(command)

        def close(self):
            self.closed = True

    class FakeSigner:
        @classmethod
        def FromRSAKeyPath(cls, path):
            state.signer_path = path
            return object()

    def keygen(path):
        state.keygen_called += 1
        Path(path).write_text("priv", encoding="utf-8")
        Path(path + ".pub").write_text("pub", encoding="utf-8")

    module = SimpleNamespace(
        TcpTransport=FakeTransport,
        AdbDevice=FakeAdbDevice,
        PythonRSASigner=FakeSigner,
        keygen=keygen,
    )
    adapter = FireTVAdapter(timeout=2.0, key_path=tmp_path / "firetv" / "adbkey")
    monkeypatch.setattr(adapter, "_load_adb", lambda: module)
    return SimpleNamespace(adapter=adapter, state=state, module=module)


def _tv_device(**extra) -> Device:
    data = {
        "id": "tv",
        "name": "Fire TV",
        "kind": "tv",
        "adapter": "firetv",
        "address": "192.168.0.50",
        "capabilities": ["media", "apps", "status"],
    }
    data.update(extra)
    return Device(**data)


def test_firetv_adapter_status_and_media(fake_adb):
    adapter = fake_adb.adapter
    device = _tv_device()
    state = asyncio.run(adapter.status(device))
    assert state["online"] is True
    assert state["current_app"] == "com.amazon.firebat"
    assert state["model"] == "AFTMM"
    assert fake_adb.state.keygen_called == 1
    assert fake_adb.state.transports[0].host == "192.168.0.50"
    assert fake_adb.state.transports[0].port == 5555
    # A conexão fica em cache para o controle remoto responder mais rápido.
    assert len(fake_adb.state.devices) == 1
    assert fake_adb.state.devices[0].closed is False

    expected = {
        "play_pause": 85,
        "next": 87,
        "previous": 88,
        "stop": 86,
        "home": 3,
        "back": 4,
        "up": 19,
        "down": 20,
        "left": 21,
        "right": 22,
        "select": 23,
        "volume_up": 24,
        "volume_down": 25,
        "mute": 164,
        "power": 26,
    }
    for action, keyevent in expected.items():
        asyncio.run(adapter.execute(device, action))
        adb = fake_adb.state.devices[-1]
        assert adb.commands[-1] == f"input keyevent {keyevent}"
    assert len(fake_adb.state.devices) == 1
    adapter.close_connections()
    assert fake_adb.state.devices[0].closed is True


def test_firetv_launch_app_allowlist_and_address_rules(fake_adb):
    adapter = fake_adb.adapter
    device = _tv_device(
        config={"apps": {"Globoplay": "com.globo.globoplay", "Bad": "not a package"}}
    )
    apps = adapter.apps_for(device)
    assert apps["YouTube"] == "com.amazon.firebat"
    assert apps["Globoplay"] == "com.globo.globoplay"
    assert "Netflix" in apps

    asyncio.run(adapter.execute(device, "launch_app", "youtube"))
    assert fake_adb.state.devices[-1].commands[-1] == (
        "monkey -p com.amazon.firebat -c android.intent.category.LEANBACK_LAUNCHER 1"
    )
    asyncio.run(adapter.execute(device, "launch_app", "globoplay"))
    assert fake_adb.state.devices[-1].commands[-1] == (
        "monkey -p com.globo.globoplay "
        "-c android.intent.category.LEANBACK_LAUNCHER 1"
    )
    with pytest.raises(AdapterError, match="allowlist"):
        asyncio.run(adapter.execute(device, "launch_app", "TikTok"))
    with pytest.raises(AdapterError, match="nome do app"):
        asyncio.run(adapter.execute(device, "launch_app", ""))
    with pytest.raises(AdapterError, match="package inválido"):
        asyncio.run(adapter.execute(device, "launch_app", "Bad"))
    with pytest.raises(AdapterError, match="não suportada"):
        asyncio.run(adapter.execute(device, "shell", "ls"))

    assert adapter._parse_address(_tv_device(address="adb://192.168.0.50:5556")) == (
        "192.168.0.50",
        5556,
    )
    assert adapter._parse_address(_tv_device(address="192.168.0.50", config={"port": 5557})) == (
        "192.168.0.50",
        5557,
    )
    with pytest.raises(AdapterError, match="rede local"):
        adapter._parse_address(_tv_device(address="8.8.8.8"))
    with pytest.raises(AdapterError, match="IP local"):
        adapter._parse_address(_tv_device(address="firetv.local"))
    allowed = FireTVAdapter(allowlist=["8.8.8.8/32"])
    assert allowed._parse_address(_tv_device(address="8.8.8.8")) == ("8.8.8.8", 5555)

    adapter.close_connections()
    fake_adb.state.connect_result = False
    with pytest.raises(AdapterError, match="recusou"):
        asyncio.run(adapter.status(device))
    fake_adb.state.connect_result = True
    fake_adb.state.connect_error = RuntimeError("sem rota")
    with pytest.raises(AdapterError, match="não consegui conectar"):
        asyncio.run(adapter.status(device))


def test_firetv_reconnects_after_dropped_connection(fake_adb):
    adapter = fake_adb.adapter
    device = _tv_device()
    state = asyncio.run(adapter.status(device))
    assert state["online"] is True
    first = fake_adb.state.devices[0]
    calls = {"count": 0}
    original = fake_adb.state.shell_handler

    def flaky(command):
        if command == "input keyevent 85":
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("conexão caiu")
        return original(command)

    fake_adb.state.shell_handler = flaky
    asyncio.run(adapter.execute(device, "play_pause"))
    assert len(fake_adb.state.devices) == 2
    assert first.closed is True
    assert fake_adb.state.devices[-1].commands[-1] == "input keyevent 85"


def test_home_service_firetv_flow_chat_and_api(monkeypatch, tmp_path, fake_adb):
    registry = Registry(tmp_path / "home.db")
    tv = registry.add_device(
        name="Fire TV",
        room="Sala",
        kind="tv",
        adapter="firetv",
        address="192.168.0.50",
        aliases=["tv", "tv da sala"],
    )
    assert tv.capabilities == ["media", "apps", "status"]
    settings = Settings()
    service = HomeService(
        settings,
        registry=registry,
        firetv_adapter=fake_adb.adapter,
    )

    intent = parse("pausa o fire tv", registry)
    assert intent.kind == "command"
    assert intent.action == "play_pause"
    assert [item.id for item in intent.devices] == [tv.id]
    intent = parse("abre o youtube na tv", registry)
    assert intent.kind == "command"
    assert intent.action == "launch_app"
    assert intent.value == "youtube"
    intent = parse("proximo no fire tv", registry)
    assert intent.action == "next"

    result = asyncio.run(service.handle("pausa o fire tv"))
    assert result is not None and result.kind == "action"
    assert "pausei/continuei" in result.reply
    assert "input keyevent 85" in fake_adb.state.commands

    result = asyncio.run(service.handle("abre o youtube na tv"))
    assert result is not None
    assert "abri youtube" in result.reply
    assert any(
        "monkey -p com.amazon.firebat" in command
        for command in fake_adb.state.commands
    )

    result = asyncio.run(service.handle("status da tv"))
    assert result is not None
    assert "app com.amazon.firebat" in result.reply

    result = asyncio.run(service.handle("abre o tiktok na tv"))
    assert result is not None
    assert "allowlist" in result.reply

    snapshot = service.snapshot()
    camera = next(item for item in snapshot["devices"] if item["id"] == tv.id)
    assert camera["apps"]["YouTube"] == "com.amazon.firebat"
    assert any(item["action"] == "play_pause" for item in snapshot["audit"])

    monkeypatch.setattr(main, "home", service)
    with TestClient(main.app) as client:
        data = client.get("/api/home").json()
        device = next(item for item in data["devices"] if item["id"] == tv.id)
        assert device["apps"]["Netflix"] == "com.netflix.ninja"
        response = client.post(
            f"/api/home/devices/{tv.id}/action",
            json={"action": "launch_app", "value": "YouTube"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["ok"] is True
        assert "abri YouTube" in body["reply"]

    monkeypatch.setattr(settings.agent, "allowed_permissions", ["home"])
    ctx = ToolContext(settings, None, None, home=service)
    result = asyncio.run(
        build_registry().execute(
            "home_control",
            {"device": "fire tv", "action": "launch_app", "value": "Netflix"},
            ctx,
        )
    )
    assert result.ok
    assert any(
        "com.netflix.ninja" in command for command in fake_adb.state.commands
    )


def test_firetv_pair_script(fake_adb, monkeypatch, capsys):
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "firetv_pair.py"
    spec = importlib.util.spec_from_file_location("firetv_pair_script", script_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "FireTVAdapter", lambda **kwargs: fake_adb.adapter)
    monkeypatch.setattr(
        sys,
        "argv",
        ["firetv_pair.py", "--host", "192.168.0.50", "--timeout", "5"],
    )
    assert module.main() == 0
    out = capsys.readouterr().out
    assert "Pareado com sucesso" in out
    assert "AFTMM" in out
