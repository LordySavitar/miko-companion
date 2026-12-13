import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import avatars_install, main
from app.avatars_install import InstallError, install_model


@pytest.fixture(autouse=True)
def _tmp_data(monkeypatch, tmp_path):
    monkeypatch.setattr(avatars_install, "DATA_DIR", tmp_path / "data")


def _model3(moc: str, texture: str = "textures/texture_00.png") -> str:
    return json.dumps(
        {
            "Version": 3,
            "FileReferences": {
                "Moc": moc,
                "Textures": [texture],
                "Physics": "model.physics3.json",
                "Motions": {"Idle": [{"File": "motions/idle.motion3.json"}]},
                "Expressions": [{"Name": "f01", "File": "expressions/f01.exp3.json"}],
            },
        }
    )


def _runtime(prefix: str, name: str) -> dict[str, bytes]:
    return {
        f"{prefix}{name}.model3.json": _model3(f"{name}.moc3").encode(),
        f"{prefix}{name}.moc3": b"moc",
        f"{prefix}textures/texture_00.png": b"png",
        f"{prefix}model.physics3.json": b"{}",
        f"{prefix}motions/idle.motion3.json": b"{}",
        f"{prefix}expressions/f01.exp3.json": b"{}",
    }


def _zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return path


def _catalog(tmp_path: Path) -> Path:
    catalog = tmp_path / "avatars.json"
    catalog.write_text(
        json.dumps(
            {
                "models": {
                    "hiyori": {
                        "name": "Hiyori Momose",
                        "folder": "Hiyori",
                        "license": "Live2D Cubism Sample Data",
                        "source": "https://example.test/hiyori",
                        "focus": {"zoom": 1.9, "offset_y": 0.75},
                        "download": {
                            "url": "https://cubism.live2d.com/sample-data/bin/hiyori/hiyori_en.zip",
                            "variants": {
                                "pro": {"prefix": "hiyori_pro/runtime/"},
                                "free": {
                                    "prefix": "hiyori_free/runtime/",
                                    "readme": "hiyori_free/ReadMe.txt",
                                },
                            },
                        },
                    },
                    "mao": {
                        "name": "Niziiro Mao",
                        "folder": "Mao",
                        "license": "Live2D Cubism Sample Data",
                        "source": "https://example.test/mao",
                        "download": {
                            "url": "https://cubism.live2d.com/sample-data/bin/mao/mao_en.zip",
                            "prefix": "runtime/",
                            "readme": "ReadMe.txt",
                        },
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    return catalog


def test_install_hiyori_free_variant(tmp_path):
    entries = {}
    entries.update(_runtime("hiyori_pro/runtime/", "pro"))
    entries.update(_runtime("hiyori_free/runtime/", "free"))
    entries["hiyori_free/ReadMe.txt"] = b"termos oficiais"
    zip_path = _zip(tmp_path / "hiyori.zip", entries)
    models = tmp_path / "ui" / "models"

    result = install_model(
        "hiyori",
        variant="free",
        zip_path=zip_path,
        models_dir=models,
        catalog_path=_catalog(tmp_path),
    )

    target = models / "Hiyori"
    assert result["folder"] == "Hiyori"
    assert (target / "free.model3.json").is_file()
    assert not (target / "pro.model3.json").exists()
    assert (target / "ReadMe.txt").read_text(encoding="utf-8") == "termos oficiais"
    sidecar = json.loads((target / "avatar.json").read_text(encoding="utf-8"))
    assert sidecar["name"] == "Hiyori Momose"
    assert sidecar["focus"]["zoom"] == 1.9


def test_install_mao_runtime(tmp_path):
    zip_path = _zip(
        tmp_path / "mao.zip",
        {
            **_runtime("runtime/", "mao"),
            "runtime/ReadMe.txt": b"mao terms",
            "runtime/mao.cmo3": b"editor only",
        },
    )
    models = tmp_path / "ui" / "models"

    install_model(
        "mao",
        zip_path=zip_path,
        models_dir=models,
        catalog_path=_catalog(tmp_path),
    )

    target = models / "Mao"
    assert (target / "mao.model3.json").is_file()
    assert (target / "ReadMe.txt").is_file()
    assert not (target / "mao.cmo3").exists()


def test_rejects_path_traversal(tmp_path):
    zip_path = _zip(
        tmp_path / "evil.zip",
        {
            "runtime/../evil.model3.json": b"{}",
            "runtime/evil.moc3": b"moc",
        },
    )

    with pytest.raises(InstallError):
        install_model(
            "mao",
            zip_path=zip_path,
            models_dir=tmp_path / "ui" / "models",
            catalog_path=_catalog(tmp_path),
        )
    assert not (tmp_path / "evil.model3.json").exists()


def test_rejects_missing_model3(tmp_path):
    zip_path = _zip(
        tmp_path / "bad.zip",
        {"runtime/textures/texture_00.png": b"png"},
    )

    with pytest.raises(InstallError):
        install_model(
            "mao",
            zip_path=zip_path,
            models_dir=tmp_path / "ui" / "models",
            catalog_path=_catalog(tmp_path),
        )


def test_replace_requires_flag(tmp_path):
    zip_path = _zip(tmp_path / "mao.zip", _runtime("runtime/", "mao"))
    models = tmp_path / "ui" / "models"
    catalog = _catalog(tmp_path)

    install_model("mao", zip_path=zip_path, models_dir=models, catalog_path=catalog)

    with pytest.raises(InstallError):
        install_model(
            "mao", zip_path=zip_path, models_dir=models, catalog_path=catalog
        )

    install_model(
        "mao",
        zip_path=zip_path,
        models_dir=models,
        catalog_path=catalog,
        replace=True,
    )
    assert (models / "Mao" / "mao.model3.json").is_file()


def test_install_api_requires_local(monkeypatch):
    job = {"running": True, "phase": "baixando", "percent": 1}
    monkeypatch.setattr(
        avatars_install, "start_install", lambda *args, **kwargs: job
    )
    monkeypatch.setattr(main.network, "client_is_local", lambda host: True)

    with TestClient(main.app) as client:
        response = client.post(
            "/api/avatars/install",
            json={"id": "hiyori", "accept_terms": True},
        )
        assert response.status_code == 200
        assert response.json()["ok"] is True

    monkeypatch.setattr(main.network, "client_is_local", lambda host: False)
    with TestClient(main.app) as client:
        response = client.post(
            "/api/avatars/install",
            json={"id": "hiyori", "accept_terms": True},
        )
        assert response.status_code == 403


def test_install_api_reports_job(monkeypatch):
    monkeypatch.setattr(
        avatars_install, "job_status", lambda: {"running": False, "percent": 100}
    )
    with TestClient(main.app) as client:
        response = client.get("/api/avatars/job")
        assert response.status_code == 200
        assert response.json()["percent"] == 100


def test_start_install_requires_terms():
    with pytest.raises(InstallError):
        avatars_install.start_install("hiyori", accept_terms=False)
