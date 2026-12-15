"""Base local: manifesto, status, instalação guiada e remoção de modelos.

O download em si é feito por `scripts/setup-local.ps1` (Ollama/whisper/fastembed).
Aqui ficam a validação do manifesto, o status mostrado na interface e o job de
instalação com progresso, sempre local à máquina.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

from .config import DATA_DIR, ROOT, Settings

log = logging.getLogger("miko.local")

MANIFEST_PATH = ROOT / "config" / "local-models.json"
SCRIPT_PATH = ROOT / "scripts" / "setup-local.ps1"
LOG_PATH = DATA_DIR / "local-setup.log"
EMBED_CACHE = DATA_DIR / "models" / "fastembed"
KINDS = {"ollama", "whisper", "fastembed", "piper"}

JOB: dict[str, Any] = {
    "id": 0,
    "running": False,
    "done": False,
    "ok": None,
    "profile": "",
    "percent": 0,
    "lines": [],
    "error": "",
    "started": 0.0,
}
_PROC: asyncio.subprocess.Process | None = None
_TASK: asyncio.Task[None] | None = None


# --------------------------------------------------------------- manifesto


def manifest() -> dict[str, Any]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8-sig"))


def profiles() -> list[dict[str, Any]]:
    data = manifest()
    return [
        {
            "id": key,
            "label": value.get("label", key),
            "approx_gb": float(value.get("approx_gb", 0)),
        }
        for key, value in data.get("profiles", {}).items()
    ]


def profile_items(profile: str) -> list[dict[str, Any]]:
    data = manifest()
    info = data["profiles"].get(profile)
    if not info:
        raise ValueError(f"Perfil desconhecido: {profile}")
    items: list[dict[str, Any]] = []
    for item_id in info.get("items", []):
        item = dict(data["items"].get(item_id) or {})
        if not item:
            continue
        item["id"] = item_id
        items.append(item)
    return items


def extras_items() -> list[dict[str, Any]]:
    """Itens opcionais fora dos perfis (ex.: visão local)."""
    data = manifest()
    items: list[dict[str, Any]] = []
    for item_id in data.get("extras", []):
        item = dict(data["items"].get(item_id) or {})
        if not item:
            continue
        item["id"] = item_id
        items.append(item)
    return items


def vision_items() -> list[dict[str, Any]]:
    """Modelos de visão local disponíveis no manifesto."""
    return [
        item
        for item in extras_items()
        if str(item.get("id") or "").startswith("vision-")
    ]


def vision_model_ids() -> set[str]:
    return {
        str(item.get("model") or "").strip()
        for item in vision_items()
        if str(item.get("model") or "").strip()
    }


def model_matches(name: str, wanted: str) -> bool:
    """Compara nomes de modelos do Ollama sem confundir tags diferentes."""
    current = (name or "").strip().lower()
    target = (wanted or "").strip().lower()
    if not current or not target:
        return False
    if current == target or current == target + ":latest":
        return True
    if ":" in target:
        return False
    return current.split(":")[0] == target


def validate_manifest() -> list[str]:
    """Erros de consistência do manifesto (usado nos testes e no status)."""
    errors: list[str] = []
    try:
        data = manifest()
    except (OSError, json.JSONDecodeError) as exc:
        return [f"manifesto inválido: {exc}"]
    items = data.get("items") or {}
    for name, item in items.items():
        if item.get("kind") not in KINDS:
            errors.append(f"{name}: tipo desconhecido {item.get('kind')!r}")
        if not item.get("model"):
            errors.append(f"{name}: sem model")
        if not item.get("license"):
            errors.append(f"{name}: sem licença")
        if item.get("kind") == "piper":
            if not item.get("voice_url") or not item.get("voice_json_url"):
                errors.append(f"{name}: sem URLs da voz")
            if not item.get("package") and not isinstance(item.get("binary_url"), dict):
                errors.append(f"{name}: sem pacote/binário do Piper")
        try:
            if float(item.get("size_gb", 0)) <= 0:
                errors.append(f"{name}: tamanho inválido")
        except (TypeError, ValueError):
            errors.append(f"{name}: tamanho inválido")
    for profile, info in (data.get("profiles") or {}).items():
        names = info.get("items") or []
        if not names:
            errors.append(f"{profile}: sem itens")
        total = 0.0
        for item_id in names:
            if item_id not in items:
                errors.append(f"{profile}: item inexistente {item_id}")
                continue
            total += float(items[item_id].get("size_gb", 0))
        approx = float(info.get("approx_gb", 0))
        if approx and total > approx * 1.35:
            errors.append(
                f"{profile}: soma {total:.2f} GB muito acima do orçamento {approx:.2f} GB"
            )
    for item_id in data.get("extras") or []:
        if item_id not in items:
            errors.append(f"extra inexistente: {item_id}")
    return errors


# ----------------------------------------------------------------- ambiente


def ollama_exe() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidate = Path(local) / "Programs" / "Ollama" / "ollama.exe"
        if candidate.exists():
            return str(candidate)
    return None


def _hf_hub() -> Path:
    base = os.environ.get("HUGGINGFACE_HUB_CACHE") or os.environ.get("HF_HOME")
    if base:
        path = Path(base)
        return path if path.name == "hub" else path / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def whisper_cached(model: str) -> bool:
    hub = _hf_hub()
    try:
        for pattern in (
            f"models--*faster-whisper-{model}",
            f"models--*whisper-{model}",
        ):
            if any(hub.glob(pattern)):
                return True
    except OSError:
        return False
    return False


def embeddings_cached() -> bool:
    try:
        return EMBED_CACHE.exists() and any(EMBED_CACHE.iterdir())
    except OSError:
        return False


def piper_ready() -> bool:
    candidates = [
        ROOT / ".venv" / "Scripts" / "piper.exe",
        ROOT / ".venv" / "bin" / "piper",
        ROOT / "vendor" / "piper" / ("piper.exe" if os.name == "nt" else "piper"),
        ROOT / "vendor" / "piper" / "piper",
    ]
    binary = next((path for path in candidates if path.exists()), None)
    if binary is None:
        found = shutil.which("piper")
        binary = Path(found) if found else None
    voices = DATA_DIR / "models" / "piper"
    try:
        has_voice = voices.exists() and any(voices.glob("*.onnx"))
    except OSError:
        has_voice = False
    return binary is not None and has_voice


async def ollama_info(settings: Settings) -> dict[str, Any]:
    url = (settings.local.ollama_url or "http://127.0.0.1:11434").rstrip("/")
    info: dict[str, Any] = {
        "url": url,
        "installed": bool(ollama_exe()),
        "running": False,
        "version": None,
        "models": [],
        "error": None,
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(1.5)) as client:
            version = await client.get(url + "/api/version")
            if version.status_code == 200:
                info["version"] = (version.json() or {}).get("version")
                info["running"] = True
            tags = await client.get(url + "/api/tags")
            if tags.status_code == 200:
                info["running"] = True
                for item in (tags.json() or {}).get("models", []):
                    if not isinstance(item, dict):
                        continue
                    info["models"].append(
                        {
                            "name": str(item.get("name") or ""),
                            "size_gb": round(float(item.get("size") or 0) / 1e9, 2),
                        }
                    )
    except Exception as exc:  # noqa: BLE001 - ausente é estado normal
        info["error"] = str(exc)
    return info


def _installed(item: dict[str, Any], info: dict[str, Any]) -> bool:
    kind = item.get("kind")
    if kind == "ollama":
        wanted = str(item.get("model") or "")
        return any(
            model_matches(str(model.get("name") or ""), wanted)
            for model in info.get("models", [])
        )
    if kind == "whisper":
        return whisper_cached(str(item.get("model") or ""))
    if kind == "fastembed":
        return embeddings_cached()
    if kind == "piper":
        return piper_ready()
    return False


async def status(
    settings: Settings,
    brain: Any = None,
    embeddings: Any = None,
) -> dict[str, Any]:
    info = await ollama_info(settings)
    profile = settings.local.profile
    if profile not in {entry["id"] for entry in profiles()}:
        profile = "leve"
    items: list[dict[str, Any]] = []
    total = 0.0
    for item in profile_items(profile):
        installed = _installed(item, info)
        size = float(item.get("size_gb", 0))
        if installed:
            total += size
        items.append(
            {
                "id": item["id"],
                "label": item.get("label", item["id"]),
                "kind": item.get("kind"),
                "model": item.get("model"),
                "size_gb": size,
                "installed": installed,
            }
        )
    extras: list[dict[str, Any]] = []
    extra_total = 0.0
    for item in extras_items():
        installed = _installed(item, info)
        size = float(item.get("size_gb", 0))
        if installed:
            extra_total += size
        extras.append(
            {
                "id": item["id"],
                "label": item.get("label", item["id"]),
                "kind": item.get("kind"),
                "model": item.get("model"),
                "size_gb": size,
                "installed": installed,
            }
        )
    result: dict[str, Any] = {
        "profile": profile,
        "profiles": profiles(),
        "items": items,
        "extras": extras,
        "installed_gb": round(total, 2),
        "extras_gb": round(extra_total, 2),
        "ollama": info,
        "embeddings": (
            embeddings.status()
            if embeddings is not None
            else {
                "available": False,
                "cached": embeddings_cached(),
                "model": settings.local.embedding_model,
                "count": 0,
            }
        ),
        "chain": list(settings.offline.chain or []),
        "manifest_errors": validate_manifest(),
        "job": job_status(),
    }
    if brain is not None:
        result["planned"] = await brain.planned()
        result["last_used"] = brain.last_used
        result["cooldowns"] = brain.cooldowns()
    return result


# --------------------------------------------------------------- instalação


def job_status() -> dict[str, Any]:
    snapshot = dict(JOB)
    snapshot["lines"] = list(JOB.get("lines") or [])[-60:]
    snapshot["elapsed"] = (
        round(time.monotonic() - float(JOB.get("started") or time.monotonic()), 1)
        if JOB.get("running")
        else 0.0
    )
    return snapshot


def _reset_job(profile: str) -> None:
    JOB.update(
        {
            "id": int(JOB.get("id", 0)) + 1,
            "running": True,
            "done": False,
            "ok": None,
            "profile": profile,
            "percent": 0,
            "lines": [],
            "error": "",
            "started": time.monotonic(),
        }
    )


async def start_install(
    settings: Settings,
    profile: str,
    only: list[str] | None = None,
    install_ollama: bool = False,
) -> dict[str, Any]:
    global _TASK
    if JOB.get("running"):
        raise RuntimeError("Já existe uma instalação em andamento.")
    if profile not in {entry["id"] for entry in profiles()}:
        raise ValueError(f"Perfil desconhecido: {profile}")
    if not SCRIPT_PATH.exists():
        raise RuntimeError(f"Instalador não encontrado: {SCRIPT_PATH}")
    args = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(SCRIPT_PATH),
        "-Profile",
        profile,
        "-Yes",
    ]
    if only:
        args += ["-Only", ",".join(only)]
    if install_ollama:
        args.append("-InstallOllama")
    else:
        args.append("-SkipOllama")
    _reset_job(profile)
    _TASK = asyncio.create_task(_run(args))
    return job_status()


async def _run(args: list[str]) -> None:
    global _PROC
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        with LOG_PATH.open("a", encoding="utf-8") as log_file:
            log_file.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(args)}\n")
            _PROC = await asyncio.create_subprocess_exec(
                *args,
                cwd=str(ROOT),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            assert _PROC.stdout is not None
            while True:
                raw = await _PROC.stdout.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", "replace").rstrip()
                line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line)
                if "\r" in line:
                    line = line.split("\r")[-1]
                line = line.strip("\x00 ")
                if not line:
                    continue
                JOB["lines"].append(line)
                if len(JOB["lines"]) > 400:
                    del JOB["lines"][:-300]
                match = re.search(r"(\d{1,3})%", line)
                if match:
                    JOB["percent"] = max(1, min(100, int(match.group(1))))
                log_file.write(line + "\n")
            code = await _PROC.wait()
        JOB["ok"] = code == 0
        if code != 0 and not JOB["error"]:
            tail = " | ".join(JOB["lines"][-3:])
            JOB["error"] = f"O instalador terminou com código {code}. {tail}"[:500]
        JOB["percent"] = 100 if code == 0 else JOB["percent"]
    except asyncio.CancelledError:
        JOB["ok"] = False
        JOB["error"] = "Instalação cancelada."
        raise
    except Exception as exc:
        JOB["ok"] = False
        JOB["error"] = str(exc)
        log.exception("falha no instalador local")
    finally:
        JOB["running"] = False
        JOB["done"] = True
        _PROC = None


async def cancel_job() -> dict[str, Any]:
    if _PROC is not None and _PROC.returncode is None:
        try:
            _PROC.terminate()
        except ProcessLookupError:
            pass
    if _TASK is not None and not _TASK.done():
        _TASK.cancel()
    JOB["running"] = False
    JOB["done"] = True
    JOB["ok"] = False
    JOB["error"] = "Instalação cancelada."
    return job_status()


# ------------------------------------------------------------------ remoção


def remove(settings: Settings, profile: str | None = None) -> dict[str, Any]:
    profile = profile or settings.local.profile
    if profile not in {entry["id"] for entry in profiles()}:
        profile = "leve"
    removed: list[str] = []
    exe = ollama_exe()
    if exe:
        for item in profile_items(profile) + extras_items():
            if item.get("kind") != "ollama":
                continue
            model = str(item.get("model") or "")
            if model in removed:
                continue
            try:
                subprocess.run(
                    [exe, "rm", model],
                    capture_output=True,
                    timeout=60,
                    check=False,
                )
                removed.append(model)
            except (OSError, subprocess.SubprocessError) as exc:
                log.warning("não consegui remover %s: %s", model, exc)
    if EMBED_CACHE.exists():
        shutil.rmtree(EMBED_CACHE, ignore_errors=True)
        removed.append("embeddings")
    piper_binary = ROOT / "vendor" / "piper"
    if piper_binary.exists():
        shutil.rmtree(piper_binary, ignore_errors=True)
        removed.append("piper")
    piper_voices = DATA_DIR / "models" / "piper"
    if piper_voices.exists():
        shutil.rmtree(piper_voices, ignore_errors=True)
        if "piper" not in removed:
            removed.append("piper")
    return {"ok": True, "profile": profile, "removed": removed}
