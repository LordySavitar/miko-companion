from pathlib import Path
from types import SimpleNamespace

from app import certs


def _network(tmp_path: Path, ip: str = "192.168.0.50"):
    cfg = SimpleNamespace(
        certfile=str(tmp_path / "miko.pem"),
        keyfile=str(tmp_path / "miko-key.pem"),
        hostname="miko.local",
        https=True,
    )
    return SimpleNamespace(cfg=cfg, enabled=True, lan_ip=lambda: ip)


def test_ensure_certificate_skips_when_ip_matches(tmp_path, monkeypatch):
    network = _network(tmp_path)
    (tmp_path / "miko.pem").write_text("cert", encoding="utf-8")
    (tmp_path / "miko-key.pem").write_text("key", encoding="utf-8")
    (tmp_path / "cert-ip.txt").write_text("192.168.0.50\n", encoding="utf-8")
    monkeypatch.setattr(certs, "find_mkcert", lambda: None)

    info = certs.ensure_certificate(network)

    assert info["ok"] is True
    assert info["regenerated"] is False
    assert info["ip_matches_cert"] is True


def test_ensure_certificate_regenerates_for_new_ip(tmp_path, monkeypatch):
    network = _network(tmp_path, "192.168.0.60")
    (tmp_path / "miko.pem").write_text("old", encoding="utf-8")
    (tmp_path / "miko-key.pem").write_text("old", encoding="utf-8")
    (tmp_path / "cert-ip.txt").write_text("192.168.0.50\n", encoding="utf-8")
    monkeypatch.setattr(certs, "find_mkcert", lambda: Path("mkcert"))

    def fake_run(command, **kwargs):
        cert_path = Path(command[command.index("-cert-file") + 1])
        key_path = Path(command[command.index("-key-file") + 1])
        cert_path.write_text("new-cert", encoding="utf-8")
        key_path.write_text("new-key", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(certs.subprocess, "run", fake_run)
    info = certs.ensure_certificate(network)

    assert info["ok"] is True
    assert info["regenerated"] is True
    assert info["cert_ip"] == "192.168.0.60"
    assert (tmp_path / "miko.pem").read_text(encoding="utf-8") == "new-cert"


def test_ensure_certificate_without_mkcert(tmp_path, monkeypatch):
    network = _network(tmp_path)
    monkeypatch.setattr(certs, "find_mkcert", lambda: None)
    info = certs.ensure_certificate(network)
    assert info["ok"] is False
    assert "mkcert" in info["error"]
