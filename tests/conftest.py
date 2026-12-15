import pytest

from app import main
from app.agent import Agent
from app.alexa import AlexaService
from app.audit import ToolAudit
from app.backups import BackupStore
from app.push import NotificationStore, PushService
from app.skills import SkillExecutor, SkillService, SkillStore
from app.style import Style
from app.tools import ToolRunner


async def _no_ollama(force: bool = False) -> dict:
    """Testes nunca falam com um Ollama real da máquina."""
    return {
        "url": "http://127.0.0.1:11434",
        "running": False,
        "models": [],
        "error": "off",
    }


async def _no_vision(force: bool = False) -> dict:
    """Visão local indisponível por padrão nos testes."""
    return {
        "url": "http://127.0.0.1:11434",
        "running": False,
        "models": [],
        "installed": False,
        "error": "off",
    }


@pytest.fixture(autouse=True)
def _offline_defaults(monkeypatch, tmp_path):
    """Mantém os testes independentes do settings.json do usuário.

    O modo local é persistido em settings.json pelo botão da interface; os testes
    não devem falhar só porque o usuário deixou o modo local ligado.
    """
    monkeypatch.setattr(main.settings.offline, "force_local", False)
    monkeypatch.setattr(main.settings.offline, "fallback", True)
    monkeypatch.setattr(main.settings.offline, "chain", ["cloud", "ollama", "local"])
    monkeypatch.setattr(main.settings.learning, "enabled", True)
    monkeypatch.setattr(main.settings.learning, "auto_learn", True)
    # embeddings exigem modelo baixado; os testes ligam quando querem testá-los
    monkeypatch.setattr(main.settings.local, "embeddings", False)
    monkeypatch.setattr(main.settings.vision, "provider", "auto")
    # os testes antigos de câmera esperam o modo de descrição; os novos ligam
    # read/objects/auto explicitamente.
    monkeypatch.setattr(main.settings.vision, "mode", "describe")
    monkeypatch.setattr(main.settings.vision, "realtime_mode", "describe")
    # a rede local é uma escolha do usuário; os testes rodam sem ela por padrão
    monkeypatch.setattr(main.settings.network, "enabled", False)
    monkeypatch.setattr(main.settings.network, "https", False)
    monkeypatch.setattr(main.settings.network, "mdns", False)
    # agente e rotinas são testados explicitamente; por padrão ficam desligados
    monkeypatch.setattr(main.settings.agent, "enabled", False)
    monkeypatch.setattr(main.settings.routines, "enabled", False)
    monkeypatch.setattr(main.settings.memory, "rolling_summary", False)
    monkeypatch.setattr(main.settings.proactive, "enabled", False)
    monkeypatch.setattr(main.settings.proactive, "check_interval", 3600)
    monkeypatch.setattr(main.settings.alexa, "enabled", False)
    monkeypatch.setattr(main.settings.alexa, "provider", "alexapy")
    monkeypatch.setattr(main.settings.alexa, "email", "")
    monkeypatch.setattr(main.settings.alexa, "amazon_url", "amazon.com.br")
    monkeypatch.setattr(main.settings.alexa, "default_device", "")
    monkeypatch.setattr(
        main,
        "alexa_service",
        AlexaService(
            main.settings, data_dir=tmp_path / "alexa", sync_settings=False
        ),
    )
    monkeypatch.setattr(
        main,
        "proactive_service",
        main.ProactiveService(main.settings, tmp_path / "proactive.json"),
    )
    monkeypatch.setattr(
        main,
        "push_service",
        PushService(tmp_path / "push_subscriptions.json", tmp_path / "vapid.pem"),
    )
    monkeypatch.setattr(
        main,
        "notification_store",
        NotificationStore(tmp_path / "notifications.json"),
    )
    monkeypatch.setattr(
        main,
        "routines",
        main.RoutineService(
            main.RoutineStore(tmp_path / "routines.json"),
            main.settings,
        ),
    )
    audit = ToolAudit(tmp_path / "audit.db")
    backups = BackupStore(tmp_path / "backups")
    monkeypatch.setattr(main, "audit", audit)
    monkeypatch.setattr(main, "backups", backups)
    tool_runner = ToolRunner(
        main.tool_registry, main.tool_policy, audit, backups
    )
    monkeypatch.setattr(main, "tool_runner", tool_runner)
    monkeypatch.setattr(
        main,
        "agent",
        Agent(main.llm, main.tool_registry, main.settings, runner=tool_runner),
    )
    skill_store = SkillStore(
        tmp_path / "skills", max_versions=main.settings.skills.max_versions
    )
    monkeypatch.setattr(main, "skill_store", skill_store)
    monkeypatch.setattr(
        main,
        "skill_service",
        SkillService(skill_store, main.settings, main.tool_registry),
    )
    monkeypatch.setattr(
        main,
        "skill_executor",
        SkillExecutor(main.tool_registry, tool_runner, main.settings),
    )
    monkeypatch.setattr(main.settings.network, "allowed_hosts", ["testserver"])
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    # personalidade isolada, sem ler data/style.json do usuário
    monkeypatch.setattr(main, "style", Style(main.settings, tmp_path / "style.json"))
    # nada de rede/Ollama/SAPI real durante os testes
    monkeypatch.setattr(main.brain, "ollama_health", _no_ollama)
    monkeypatch.setattr(main.vision, "local_status", _no_vision)
    monkeypatch.setattr(main.tts, "sapi_ready", lambda: False)
    monkeypatch.setattr(main.tts, "sapi_voices", lambda force=False: [])
    # Kokoro é opcional e o modelo não deve influenciar os testes.
    monkeypatch.setattr(
        "app.tts_kokoro.KokoroEngine.available", lambda self: False
    )
    monkeypatch.setattr(
        "app.tts_kokoro.KokoroEngine.reason_unavailable", lambda self: "teste"
    )
    main.brain.reset_cooldowns()
    main.brain.last_used = None
