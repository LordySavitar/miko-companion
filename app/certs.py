"""Certificado local do mkcert e regeneração quando o IP muda.

A CA local é a âncora de confiança instalada no celular. O certificado do
servidor é uma folha assinada por ela; gerar outra folha para o IP novo mantém
a confiança sem reinstalar a CA no aparelho.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .config import ROOT

log = logging.getLogger("miko.certs")
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _resolve(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def cert_ip_file(certfile: Path) -> Path:
    return certfile.parent / "cert-ip.txt"


def read_cert_ip(certfile: Path) -> str:
    try:
        return cert_ip_file(certfile).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def find_mkcert() -> Path | None:
    found = shutil.which("mkcert")
    if found:
        return Path(found)
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    root = Path(local) / "Microsoft" / "WinGet"
    links = root / "Links" / "mkcert.exe"
    if links.is_file():
        return links
    packages = root / "Packages"
    if packages.is_dir():
        for candidate in packages.glob("FiloSottile.mkcert_*/mkcert.exe"):
            if candidate.is_file():
                return candidate
        for candidate in packages.rglob("mkcert.exe"):
            if candidate.is_file():
                return candidate
    return None


def status(network: Any) -> dict[str, Any]:
    certfile = _resolve(network.cfg.certfile)
    keyfile = _resolve(network.cfg.keyfile)
    current_ip = network.lan_ip()
    cert_ip = read_cert_ip(certfile)
    return {
        "cert_exists": certfile.is_file() and keyfile.is_file(),
        "cert_ip": cert_ip,
        "current_ip": current_ip,
        "ip_matches_cert": bool(current_ip and cert_ip == current_ip),
        "mkcert": str(find_mkcert() or ""),
    }


def ensure_certificate(network: Any) -> dict[str, Any]:
    """Gera a folha do certificado para o IP atual se ela estiver velha.

    Só roda quando a rede local e HTTPS estão ativos. Em caso de falha, mantém
    o certificado existente e devolve o erro para o log/UI.
    """
    info = status(network)
    if not network.enabled or not network.cfg.https:
        return info
    current_ip = info["current_ip"]
    if not current_ip:
        return {**info, "ok": False, "error": "IP da LAN não detectado"}

    certfile = _resolve(network.cfg.certfile)
    keyfile = _resolve(network.cfg.keyfile)
    if info["cert_exists"] and info["ip_matches_cert"]:
        return {**info, "ok": True, "regenerated": False}

    mkcert = find_mkcert()
    if mkcert is None:
        return {
            **info,
            "ok": False,
            "regenerated": False,
            "error": "mkcert não encontrado; rode scripts/network-setup.ps1",
        }

    hostname = (network.cfg.hostname or "miko.local").strip() or "miko.local"
    certfile.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(mkcert),
        "-cert-file",
        str(certfile),
        "-key-file",
        str(keyfile),
        current_ip,
        hostname,
        "localhost",
        "127.0.0.1",
    ]
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            timeout=90,
            check=False,
            creationflags=CREATE_NO_WINDOW,
        )
    except OSError as exc:
        return {**info, "ok": False, "regenerated": False, "error": str(exc)}
    if proc.returncode != 0 or not certfile.is_file() or not keyfile.is_file():
        error = (proc.stderr or proc.stdout or b"").decode("utf-8", "replace")[:300]
        return {
            **info,
            "ok": False,
            "regenerated": False,
            "error": error or "mkcert falhou",
        }
    cert_ip_file(certfile).write_text(current_ip + "\n", encoding="utf-8")
    log.info("certificado renovado para o IP %s", current_ip)
    return {
        **status(network),
        "ok": True,
        "regenerated": True,
        "command": " ".join(command),
    }
