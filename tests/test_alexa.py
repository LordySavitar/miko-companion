import asyncio
import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient

from app import config as config_module
from app import main
from app.alexa import AlexaError, AlexaService, parse_alexa_command
from app.config import Settings
from app.tools import ToolContext, build_registry


def _parser_cases():
    return [
        ("Fale no Echo que a pizza chegou!", ("speak", "a pizza chegou!")),
        ("peça ao Echo para dizer bom dia", ("speak", "bom dia")),
        ("mande o echo falar oi", ("speak", "oi")),
        ("echo, anuncie que já está pronto", ("speak", "já está pronto")),
        ("execute a rotina Cinema no Echo", ("routine", "Cinema")),
        (
            "peça ao echo para rodar a rotina boa noite",
            ("routine", "boa noite"),
        ),
        ("echo, rode a rotina cinema", ("routine", "cinema")),
        ("volume do echo em 40", ("volume", "40")),
        ("mude o volume do echo para 50%", ("volume", "50")),
        ("echo, volume 30", ("volume", "30")),
        ("pare o som do echo", ("stop", None)),
        ("echo, pare", ("stop", None)),
    ]


def test_parse_alexa_commands():
    for text, expected in _parser_cases():
        assert parse_alexa_command(text) == expected, text
    assert parse_alexa_command("apague a luz da sala") is None
    assert parse_alexa_command("") is None
    assert parse_alexa_command("fale no echo") is None


def test_save_alexa_persists_without_secrets(tmp_path, monkeypatch):
    target = tmp_path / "settings.json"
    target.write_text(
        json.dumps({"host": "127.0.0.1", "alexa": {"custom": "x"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config_module, "SETTINGS_FILE", target)
    settings = Settings()
    settings.save_alexa(
        enabled=True,
        provider="alexapy",
        email="user@example.com",
        amazon_url="https://amazon.com.br/",
        default_device="G000",
    )
    raw = json.loads(target.read_text(encoding="utf-8"))
    assert raw["host"] == "127.0.0.1"
    assert raw["alexa"]["custom"] == "x"
    assert raw["alexa"]["enabled"] is True
    assert raw["alexa"]["provider"] == "alexapy"
    assert raw["alexa"]["email"] == "user@example.com"
    assert raw["alexa"]["amazon_url"] == "amazon.com.br"
    assert raw["alexa"]["default_device"] == "G000"
    text = json.dumps(raw).lower()
    assert "password" not in text
    assert "cookie" not in text
    assert settings.alexa.enabled is True
    with pytest.raises(ValueError):
        settings.save_alexa(provider="outro")
    with pytest.raises(ValueError):
        settings.save_alexa(email="invalido")
    with pytest.raises(ValueError):
        settings.save_alexa(amazon_url="http://ruim/path")


@pytest.fixture
def fake_env(monkeypatch, tmp_path):
    class FakeLogin:
        instances: ClassVar[list] = []
        fail_login = False
        fail_cookie = False

        def __init__(
            self,
            *,
            url,
            email,
            password,
            outputpath,
            otp_secret="",
            **kwargs,
        ):
            self.url = url
            self.email = email
            self.password = password
            self.outputpath = outputpath
            self.status = {}
            self.session = SimpleNamespace(closed=False)
            self.closed = False
            FakeLogin.instances.append(self)

        async def load_cookie(self):
            if FakeLogin.fail_cookie:
                return {}
            return {"session": "fake"}

        async def login(self, data=None, **kwargs):
            if FakeLogin.fail_login:
                self.status = {"login_failed": "invalid"}
            else:
                self.status = {"login_successful": True}

        async def close(self):
            self.closed = True
            self.session.closed = True

    class FakeAPI:
        devices: ClassVar[list[dict]] = [
            {
                "serialNumber": "G000",
                "deviceType": "ECHO",
                "deviceFamily": "ECHO",
                "name": "Echo Dot da sala",
                "accountName": "Echo Dot da sala",
                "online": True,
            },
            {
                "serialNumber": "F111",
                "deviceType": "AFT",
                "deviceFamily": "FIRE_TV",
                "name": "Fire TV",
                "accountName": "Fire TV",
                "online": True,
            },
        ]
        calls: ClassVar[list] = []

        def __init__(self, device, login):
            self.device = device
            self.login = login

        @staticmethod
        async def get_devices(login):
            return [dict(item) for item in FakeAPI.devices]

        async def send_announcement(self, message, **kwargs):
            FakeAPI.calls.append(("send_announcement", message, kwargs))

        async def run_routine(self, utterance, **kwargs):
            FakeAPI.calls.append(("run_routine", utterance, kwargs))

        async def set_volume(self, volume, **kwargs):
            FakeAPI.calls.append(("set_volume", volume, kwargs))

        async def stop(self, **kwargs):
            FakeAPI.calls.append(("stop", None, kwargs))

    module = SimpleNamespace(AlexaLogin=FakeLogin, AlexaAPI=FakeAPI)
    monkeypatch.setattr(main.settings.alexa, "enabled", True)
    monkeypatch.setattr(main.settings.alexa, "provider", "alexapy")
    monkeypatch.setattr(main.settings.alexa, "email", "user@example.com")
    monkeypatch.setattr(main.settings.alexa, "amazon_url", "amazon.com.br")
    monkeypatch.setattr(main.settings.alexa, "default_device", "")
    service = AlexaService(main.settings, data_dir=tmp_path / "alexa")
    storage = (tmp_path / "alexa" / ".storage")
    storage.mkdir(parents=True, exist_ok=True)
    cookie = storage / "alexa_media.user@example.com.cookies"
    cookie.write_text("sessao-fake", encoding="utf-8")
    monkeypatch.setattr(service, "_import_alexapy", lambda: module)
    return SimpleNamespace(
        service=service,
        module=module,
        FakeLogin=FakeLogin,
        FakeAPI=FakeAPI,
        calls=FakeAPI.calls,
        cookie=cookie,
        tmp_path=tmp_path,
    )


def test_alexa_login_script_with_fake_alexapy(tmp_path, monkeypatch):
    created = {"proxies": [], "logins": []}

    class ScriptLogin:
        def __init__(
            self,
            *,
            url,
            email,
            password,
            outputpath,
            otp_secret="",
            debug=False,
            **kwargs,
        ):
            self.url = url
            self.email = email
            self.password = password
            self.outputpath = outputpath
            self.debug = debug
            self.status = {}
            self.authorization_code = None
            self.access_token = None
            self.closed = False
            created["logins"].append(self)

        async def load_cookie(self):
            return {}

        async def login(self, data=None, **kwargs):
            self.status = {"login_successful": True}

        async def test_loggedin(self):
            return bool(self.authorization_code or self.access_token)

        async def finalize_login(self):
            self.status = {"login_successful": True}

        async def save_cookiefile(self):
            target = Path(
                self.outputpath(".storage/alexa_media." + self.email + ".cookies")
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("cookie", encoding="utf-8")

        async def close(self):
            self.closed = True

    class ScriptProxy:
        def __init__(self, login, base_url):
            self.login = login
            self.base_url = base_url
            self.started = False
            self.stopped = False
            self.session = SimpleNamespace(timeout=None)
            created["proxies"].append(self)

        async def start_proxy(self, host=None, ssl_context=None, **kwargs):
            self.started = True
            self.login.authorization_code = "codigo"
            self.login.access_token = "token"
            self.finished.set()

        async def stop_proxy(self, delay=0):
            self.stopped = True

        def access_url(self):
            return "http://127.0.0.1:9999/login"

        async def test_amazon_url(self, resp, data, query):
            return "Successfully logged in"

    class ScriptAPI:
        @staticmethod
        async def get_devices(login):
            return [
                {
                    "serialNumber": "G000",
                    "deviceType": "ECHO",
                    "deviceFamily": "ECHO",
                    "name": "Echo Dot",
                    "accountName": "Echo Dot",
                }
            ]

    fake_module = SimpleNamespace(
        AlexaLogin=ScriptLogin, AlexaAPI=ScriptAPI, AlexaProxy=ScriptProxy
    )
    monkeypatch.setitem(sys.modules, "alexapy", fake_module)
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "alexa_login.py"
    spec = importlib.util.spec_from_file_location("alexa_login_script", script_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    saved = {}
    saved_calls = []

    class FakeSettings:
        alexa = SimpleNamespace(enabled=True)

        def save_alexa(self, **kwargs):
            saved_calls.append(dict(kwargs))
            saved.update(kwargs)

    monkeypatch.setattr(module, "DATA_DIR", tmp_path)
    monkeypatch.setattr(module, "Settings", SimpleNamespace(load=lambda: FakeSettings()))
    monkeypatch.setattr(module, "webbrowser", SimpleNamespace(open=lambda url: True))
    code = asyncio.run(
        module.connect(
            SimpleNamespace(
                email="user@example.com",
                url="amazon.com.br",
                otp_secret="",
                device="",
                enable=True,
                direct=False,
                timeout=5.0,
                debug=False,
            )
        )
    )
    assert code == 0
    assert saved == {
        "enabled": True,
        "provider": "alexapy",
        "email": "user@example.com",
        "amazon_url": "amazon.com.br",
        "default_device": "G000",
    }
    assert "senha-secreta" not in json.dumps(saved)
    assert saved_calls and saved_calls[0]["email"] == "user@example.com"
    assert saved_calls[0]["provider"] == "alexapy"
    assert len(saved_calls) >= 2
    assert created["proxies"] and created["proxies"][0].started
    assert created["proxies"][0].stopped
    assert created["logins"][0].password == ""
    cookie = tmp_path / "alexa" / ".storage" / "alexa_media.user@example.com.cookies"
    assert cookie.exists()


def test_alexa_login_script_direct_unknown_status(tmp_path, monkeypatch, capsys):
    class DirectLogin:
        def __init__(self, **kwargs):
            self.status = {}
            self.url = kwargs.get("url", "amazon.com.br")
            self.closed = False

        async def load_cookie(self):
            return {}

        async def login(self, data=None, **kwargs):
            self.status = {}

        async def close(self):
            self.closed = True

    fake_module = SimpleNamespace(
        AlexaLogin=DirectLogin,
        AlexaAPI=SimpleNamespace(get_devices=None),
        AlexaProxy=SimpleNamespace,
    )
    monkeypatch.setitem(sys.modules, "alexapy", fake_module)
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "alexa_login.py"
    spec = importlib.util.spec_from_file_location("alexa_login_direct", script_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "DATA_DIR", tmp_path)
    monkeypatch.setattr(module.getpass, "getpass", lambda prompt="": "senha")
    code = asyncio.run(
        module.connect(
            SimpleNamespace(
                email="user@example.com",
                url="amazon.com.br",
                otp_secret="",
                device="",
                enable=False,
                direct=True,
                timeout=5.0,
                debug=False,
            )
        )
    )
    out = capsys.readouterr().out
    assert code == 2
    assert "login pelo navegador" in out


def test_alexa_service_reloads_external_settings(tmp_path, monkeypatch):
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(
        json.dumps({"alexa": {"enabled": False, "provider": "alexapy", "email": ""}}),
        encoding="utf-8",
    )
    settings = Settings()
    settings.alexa.email = ""
    settings.alexa.enabled = False
    service = AlexaService(
        settings,
        data_dir=tmp_path / "alexa",
        settings_path=settings_file,
    )
    monkeypatch.setattr(service, "_import_alexapy", lambda: SimpleNamespace())
    assert service.snapshot()["ready"] is False

    storage = tmp_path / "alexa" / ".storage"
    storage.mkdir(parents=True, exist_ok=True)
    cookie = storage / "alexa_media.user@example.com.cookies"
    cookie.write_text("sessao", encoding="utf-8")
    settings_file.write_text(
        json.dumps(
            {
                "alexa": {
                    "enabled": True,
                    "provider": "alexapy",
                    "email": "user@example.com",
                    "amazon_url": "amazon.com.br",
                    "default_device": "G000",
                }
            }
        ),
        encoding="utf-8",
    )
    future = time.time_ns() + 2_000_000_000
    os.utime(settings_file, ns=(future, future))
    snapshot = service.snapshot()
    assert snapshot["email"] == "user@example.com"
    assert snapshot["default_device"] == "G000"
    assert snapshot["linked"] is True
    assert snapshot["ready"] is True
    assert settings.alexa.email == "user@example.com"
    assert settings.alexa.default_device == "G000"


def test_snapshot_disabled_and_local_option(monkeypatch, tmp_path):
    monkeypatch.setattr(main.settings.alexa, "enabled", False)
    monkeypatch.setattr(main.settings.alexa, "provider", "alexapy")
    monkeypatch.setattr(main.settings.alexa, "email", "")
    service = AlexaService(main.settings, data_dir=tmp_path / "alexa")
    monkeypatch.setattr(service, "_import_alexapy", lambda: SimpleNamespace())
    snapshot = service.snapshot()
    assert snapshot["enabled"] is False
    assert snapshot["ready"] is False
    assert {item["id"] for item in snapshot["providers"]} == {"alexapy", "local"}
    local = next(item for item in snapshot["providers"] if item["id"] == "local")
    assert local["available"] is True
    assert "Hue" in local["label"]
    assert "scripts/alexa_login.py" in snapshot["message"]

    monkeypatch.setattr(main.settings.alexa, "enabled", True)
    monkeypatch.setattr(main.settings.alexa, "provider", "local")
    local_snapshot = service.snapshot()
    assert local_snapshot["provider"] == "local"
    assert local_snapshot["ready"] is False
    assert local_snapshot["local_ready"] is False
    assert "Ponte local" in local_snapshot["message"]
    with pytest.raises(AlexaError, match="ponte Hue"):
        asyncio.run(service.speak("oi"))


def test_missing_cookie_and_auth_failure(fake_env):
    service = fake_env.service
    fake_env.cookie.unlink()
    snapshot = service.snapshot()
    assert snapshot["linked"] is False
    assert snapshot["ready"] is False
    assert "scripts/alexa_login.py" in snapshot["message"]
    with pytest.raises(AlexaError, match="Sessão da Amazon"):
        asyncio.run(service.speak("oi"))

    fake_env.cookie.write_text("sessao-fake", encoding="utf-8")
    fake_env.FakeLogin.fail_login = True
    with pytest.raises(AlexaError, match="autenticar"):
        asyncio.run(service.speak("oi"))
    assert service._login is None

    fake_env.FakeLogin.fail_login = False
    before = len(fake_env.FakeLogin.instances)

    async def twice():
        await service.speak("oi")
        await service.speak("de novo")

    asyncio.run(twice())
    assert len(fake_env.FakeLogin.instances) == before + 1


def test_speak_routine_volume_stop_and_audit(fake_env):
    service = fake_env.service
    calls = fake_env.calls

    reply = asyncio.run(service.speak("Bom dia"))
    assert "todos os Echoes" in reply
    assert calls[-1] == (
        "send_announcement",
        "Bom dia",
        {"method": "speak", "all_devices": True},
    )

    main.settings.alexa.default_device = "G000"
    reply = asyncio.run(service.speak("Teste na sala"))
    assert "Echo Dot da sala" in reply
    assert calls[-1] == (
        "send_announcement",
        "Teste na sala",
        {"method": "speak", "targets": ["G000"]},
    )

    reply = asyncio.run(service.speak("Outro", device="echo dot da sala"))
    assert "Echo Dot da sala" in reply
    assert calls[-1][2]["targets"] == ["G000"]

    with pytest.raises(AlexaError):
        asyncio.run(service.speak(""))
    with pytest.raises(AlexaError):
        asyncio.run(service.speak("x" * 501))
    with pytest.raises(AlexaError):
        asyncio.run(service.speak("oi", device="inexistente"))

    reply = asyncio.run(service.run_routine("Cinema"))
    assert "Cinema" in reply
    assert calls[-1][:2] == ("run_routine", "Cinema")

    reply = asyncio.run(service.set_volume(40))
    assert "40%" in reply
    assert calls[-1][:2] == ("set_volume", 0.4)
    with pytest.raises(AlexaError):
        asyncio.run(service.set_volume(101))

    reply = asyncio.run(service.stop())
    assert "Parei" in reply
    assert calls[-1][:2] == ("stop", None)

    snapshot = service.snapshot()
    assert snapshot["ready"] is True
    assert [item["name"] for item in snapshot["devices"]] == [
        "Echo Dot da sala",
        "Fire TV",
    ]
    audit = snapshot["audit"]
    assert len(audit) >= 4
    assert {item["action"] for item in audit} >= {
        "speak",
        "routine",
        "volume",
        "stop",
    }
    assert any(item["ok"] is False for item in audit)


def test_handle_deterministic_commands(fake_env, monkeypatch):
    service = fake_env.service
    assert asyncio.run(service.handle("nada a ver")) is None

    result = asyncio.run(service.handle("fale no echo que chegou"))
    assert result is not None and result.kind == "alexa"
    assert "Falei no Echo" in result.reply
    assert result.state is not None
    assert fake_env.calls[-1][1] == "chegou"

    result = asyncio.run(service.handle("echo, volume 25"))
    assert result is not None and "25%" in result.reply
    result = asyncio.run(service.handle("pare o echo"))
    assert result is not None and "Parei" in result.reply

    monkeypatch.setattr(main.settings.alexa, "enabled", False)
    disabled = asyncio.run(service.handle("fale no echo que oi"))
    assert disabled is not None and disabled.kind == "error"
    assert "desligada" in disabled.reply


def test_api_and_tools(fake_env, monkeypatch):
    monkeypatch.setattr(main, "alexa_service", fake_env.service)
    client = TestClient(main.app)
    snapshot = client.get("/api/alexa").json()
    assert snapshot["provider"] == "alexapy"
    assert snapshot["enabled"] is True

    response = client.post("/api/alexa/speak", json={"message": "Oi", "device": ""})
    assert response.status_code == 200
    assert "Falei no Echo" in response.json()["reply"]
    bad = client.post("/api/alexa/speak", json={"message": ""})
    assert bad.status_code == 400

    calls = {}

    def fake_save(**kwargs):
        calls.update(kwargs)

    monkeypatch.setattr(main.settings, "save_alexa", fake_save)
    response = client.post(
        "/api/alexa/config",
        json={"enabled": True, "provider": "local", "default_device": "G000"},
    )
    assert response.status_code == 200
    assert calls == {
        "enabled": True,
        "provider": "local",
        "email": None,
        "amazon_url": None,
        "default_device": "G000",
        "local_port": None,
        "local_ip": None,
        "local_expose": None,
    }

    settings = main.settings
    monkeypatch.setattr(settings.agent, "allowed_permissions", ["home"])
    registry = build_registry()
    ctx = ToolContext(settings, None, None, alexa=fake_env.service)
    result = asyncio.run(
        registry.execute("alexa_speak", {"message": "Pela ferramenta"}, ctx)
    )
    assert result.ok
    routine = registry.get("alexa_routine")
    assert routine is not None and routine.requires_confirmation
    result = asyncio.run(
        registry.execute("alexa_volume", {"level": 30}, ctx)
    )
    assert result.ok
    result = asyncio.run(registry.execute("alexa_stop", {}, ctx))
    assert result.ok
