import json
from pathlib import Path

from fastapi.testclient import TestClient

from app import avatars, main
from app import config as config_module
from app.config import AvatarConfig, Settings


def _write_model(
    root: Path,
    folder: str,
    *,
    expressions: tuple[str, ...] = ("f00", "f01"),
    groups: list[dict] | None = None,
) -> Path:
    model_dir = root / folder
    model_dir.mkdir(parents=True, exist_ok=True)
    data = {
        "Version": 3,
        "FileReferences": {
            "Moc": f"{folder}.moc3",
            "Expressions": [
                {"Name": name, "File": f"expressions/{name}.exp3.json"}
                for name in expressions
            ],
            "Motions": {"Idle": []},
        },
        "Groups": groups
        if groups is not None
        else [
            {
                "Target": "Parameter",
                "Name": "LipSync",
                "Ids": ["ParamMouthOpenY", "ParamMouthForm"],
            }
        ],
    }
    path = model_dir / f"{folder}.model3.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_scan_reads_expressions_and_mouth(tmp_path):
    ui = tmp_path / "ui"
    models = ui / "models"
    _write_model(models, "Haru")

    found = avatars.scan(models, ui)

    assert len(found) == 1
    info = found[0]
    assert info["folder"] == "Haru"
    assert info["model"] == "/models/Haru/Haru.model3.json"
    assert info["expressions"] == ["f00", "f01"]
    assert info["lip_params"] == ["ParamMouthOpenY", "ParamMouthForm"]


def test_describe_merges_catalog_sidecar_and_installed(tmp_path):
    ui = tmp_path / "ui"
    models = ui / "models"
    _write_model(models, "Haru")
    (models / "Haru" / "avatar.json").write_text(
        json.dumps(
            {
                "name": "Haru Custom",
                "license": "Licença local",
                "focus": {"zoom": 1.85},
            }
        ),
        encoding="utf-8",
    )
    catalog = tmp_path / "avatars.json"
    catalog.write_text(
        json.dumps(
            {
                "models": {
                    "haru": {
                        "name": "Haru",
                        "folder": "Haru",
                        "license": "Sample",
                        "source": "https://example.test/haru",
                        "focus": {"zoom": 1.5, "offset_y": 0.4},
                        "expressions": {"happy": "f01"},
                    },
                    "mao": {
                        "name": "Mao",
                        "folder": "Mao",
                        "license": "Sample",
                        "source": "https://example.test/mao",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    settings = Settings()
    settings.avatar = AvatarConfig(
        mode="live2d", model="/models/Haru/Haru.model3.json", zoom=1.7
    )

    data = avatars.describe(
        settings, models_dir=models, catalog_path=catalog, ui_dir=ui
    )

    assert data["models_dir"] == str(models)
    assert data["active"]["zoom"] == 1.7
    haru = next(entry for entry in data["models"] if entry["id"] == "haru")
    assert haru["installed"] is True
    assert haru["model"] == "/models/Haru/Haru.model3.json"
    assert haru["name"] == "Haru Custom"
    assert haru["license"] == "Licença local"
    assert haru["focus"]["zoom"] == 1.85
    assert haru["focus"]["offset_y"] == 0.4
    mao = next(entry for entry in data["models"] if entry["id"] == "mao")
    assert mao["installed"] is False
    assert mao["model"] == ""


def test_describe_lists_models_outside_catalog(tmp_path):
    ui = tmp_path / "ui"
    models = ui / "models"
    _write_model(models, "Amika")
    catalog = tmp_path / "avatars.json"
    catalog.write_text(json.dumps({"models": {}}), encoding="utf-8")

    data = avatars.describe(
        Settings(), models_dir=models, catalog_path=catalog, ui_dir=ui
    )

    entry = data["models"][0]
    assert entry["id"] == "amika"
    assert entry["recommended"] is False
    assert entry["installed"] is True
    assert entry["model"] == "/models/Amika/Amika.model3.json"


def test_resolve_model_blocks_paths_outside_models(tmp_path):
    ui = tmp_path / "ui"
    models = ui / "models"
    path = _write_model(models, "Haru")

    assert (
        avatars.resolve_model(None, "/models/Haru/Haru.model3.json", models_dir=models)
        == path
    )
    assert avatars.resolve_model(None, "/other/Haru.model3.json", models_dir=models) is None
    assert (
        avatars.resolve_model(None, "/models/../fora.model3.json", models_dir=models)
        is None
    )
    assert (
        avatars.resolve_model(None, "/models/Haru/nada.model3.json", models_dir=models)
        is None
    )


def test_save_avatar_persists_and_clamps(monkeypatch, tmp_path):
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(json.dumps({"llm": {"model": "teste"}}), encoding="utf-8")
    monkeypatch.setattr(config_module, "SETTINGS_FILE", settings_file)
    settings = Settings()

    settings.save_avatar(
        mode="live2d",
        model=" /models/Haru/Haru.model3.json ",
        zoom=9,
        offset_x=-3,
        offset_y=4,
        focus="invalido",
        mouth_gain=9,
        expressions={"happy": "f01"},
    )

    data = json.loads(settings_file.read_text(encoding="utf-8"))
    assert data["llm"]["model"] == "teste"
    avatar = data["avatar"]
    assert avatar["model"] == "/models/Haru/Haru.model3.json"
    assert avatar["zoom"] == 6.0
    assert avatar["offset_x"] == -0.5
    assert avatar["offset_y"] == 0.9
    assert avatar["focus"] == "face"
    assert avatar["mouth_gain"] == 3.0
    assert avatar["expressions"] == {"happy": "f01"}
    assert settings.avatar.zoom == 6.0


def test_avatar_api_lists_and_validates_model(monkeypatch):
    monkeypatch.setattr(
        main.avatars,
        "describe",
        lambda settings: {
            "models": [],
            "models_dir": "ui/models",
            "active": {"mode": "doll"},
        },
    )
    monkeypatch.setattr(main.avatars, "resolve_model", lambda settings, model: None)
    saved: dict[str, object] = {}
    monkeypatch.setattr(
        main.settings, "save_avatar", lambda **kwargs: saved.update(kwargs)
    )

    with TestClient(main.app) as client:
        listing = client.get("/api/avatars")
        assert listing.status_code == 200
        assert listing.json()["models"] == []

        invalid = client.post(
            "/api/avatar",
            json={"mode": "live2d", "model": "/models/Nada/Nada.model3.json"},
        )
        assert invalid.status_code == 400

        valid = client.post(
            "/api/avatar",
            json={"mode": "doll", "model": "", "zoom": 1.5, "offset_y": 0.4},
        )
        assert valid.status_code == 200
        assert valid.json()["ok"] is True
        assert saved["mode"] == "doll"
        assert saved["zoom"] == 1.5
