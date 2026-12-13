"""Download e instalação segura dos modelos Live2D oficiais.

Os modelos continuam fora do git: o instalador baixa o ZIP oficial da Live2D,
extrai apenas a pasta de runtime, valida as referências do ``.model3.json`` e
move o resultado para ``ui/models/<pasta>``. Nada é redistribuído pelo projeto.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import threading
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from . import avatars
from .config import DATA_DIR

log = logging.getLogger("miko.avatars.install")

MAX_DOWNLOAD = 200 * 1024 * 1024
MAX_UNCOMPRESSED = 120 * 1024 * 1024
MAX_FILES = 1200
CHUNK = 64 * 1024
ALLOWED_SUFFIXES = {
    ".json",
    ".moc3",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".wav",
    ".mp3",
    ".txt",
}
ALLOWED_HOSTS = {"cubism.live2d.com"}

Progress = Callable[[str, int, int], None]

JOB: dict[str, Any] = {
    "running": False,
    "done": False,
    "phase": "",
    "model": "",
    "downloaded": 0,
    "total": 0,
    "percent": 0,
    "error": None,
    "result": None,
}
_TASK: asyncio.Task[None] | None = None
_CANCEL = threading.Event()


class InstallError(Exception):
    """Falha controlada do instalador de modelos."""


def job_status() -> dict[str, Any]:
    return dict(JOB)


def _reset_job(model_id: str) -> None:
    JOB.update(
        {
            "running": True,
            "done": False,
            "phase": "preparando",
            "model": model_id,
            "downloaded": 0,
            "total": 0,
            "percent": 0,
            "error": None,
            "result": None,
        }
    )


def _job_progress(phase: str, downloaded: int = 0, total: int = 0) -> None:
    percent = int(downloaded * 100 / total) if total else JOB.get("percent", 0)
    JOB.update(
        phase=phase,
        downloaded=int(downloaded),
        total=int(total),
        percent=max(0, min(100, percent)),
    )


def _entry(model_id: str, catalog_path: Path | None = None) -> dict[str, Any]:
    catalog = avatars._catalog(catalog_path)
    entry = catalog.get(model_id)
    if not entry:
        raise InstallError("Modelo não encontrado no catálogo.")
    if not isinstance(entry.get("download"), dict):
        raise InstallError("Este modelo não tem download oficial configurado.")
    return entry


def _download_spec(
    entry: dict[str, Any], variant: str | None
) -> tuple[dict[str, Any], str, str | None, str | None]:
    download = entry["download"]
    variants = download.get("variants")
    chosen: str | None = None
    readme: str | None = download.get("readme")
    prefix = str(download.get("prefix") or "runtime/")
    if isinstance(variants, dict) and variants:
        chosen = variant or download.get("default_variant") or next(iter(variants))
        spec = variants.get(chosen)
        if not isinstance(spec, dict):
            raise InstallError("Variante de modelo desconhecida.")
        prefix = str(spec.get("prefix") or prefix)
        readme = spec.get("readme") or readme
    if not prefix.endswith("/"):
        prefix += "/"
    return download, prefix, readme, chosen


def _safe_relative(name: str, prefix: str) -> str | None:
    normalized = name.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized.startswith("/") or not normalized.startswith(prefix):
        return None
    rel = normalized[len(prefix) :]
    if not rel or rel.endswith("/"):
        return None
    if rel.startswith("/") or ":" in rel.split("/", 1)[0]:
        return None
    parts = Path(rel).parts
    if any(part in ("", ".", "..") for part in parts):
        return None
    return "/".join(parts)


def _check_file(base: Path, rel: str) -> None:
    if not rel:
        return
    target = (base / rel).resolve()
    if base.resolve() not in target.parents and target != base.resolve():
        raise InstallError("O modelo referencia um arquivo fora da pasta.")
    if not target.is_file():
        raise InstallError(f"Arquivo do modelo ausente: {rel}")


def _validate_model(target: Path) -> Path:
    models = sorted(target.rglob("*.model3.json"))
    if not models:
        raise InstallError("O ZIP não contém um arquivo .model3.json.")
    if len(models) > 1:
        raise InstallError("O ZIP contém mais de um modelo; instale um por vez.")
    model = models[0]
    try:
        data = json.loads(model.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InstallError(f"Modelo inválido: {exc}") from exc
    refs = data.get("FileReferences")
    if not isinstance(refs, dict):
        raise InstallError("O .model3.json não tem FileReferences.")
    moc = refs.get("Moc")
    if not isinstance(moc, str) or not moc:
        raise InstallError("O modelo não tem arquivo .moc3.")
    _check_file(model.parent, moc)
    textures = refs.get("Textures")
    if not isinstance(textures, list) or not textures:
        raise InstallError("O modelo não tem texturas.")
    for texture in textures:
        if isinstance(texture, str):
            _check_file(model.parent, texture)
    for key in ("Physics", "Pose", "DisplayInfo"):
        value = refs.get(key)
        if isinstance(value, str) and value:
            _check_file(model.parent, value)
    for expression in refs.get("Expressions") or []:
        if isinstance(expression, dict) and isinstance(expression.get("File"), str):
            _check_file(model.parent, expression["File"])
    motions = refs.get("Motions")
    if isinstance(motions, dict):
        for entries in motions.values():
            for motion in entries or []:
                if isinstance(motion, dict) and isinstance(motion.get("File"), str):
                    _check_file(model.parent, motion["File"])
    return model


def _download(url: str, dest: Path, progress: Progress, cancel: threading.Event) -> int:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise InstallError("Endereço de download não permitido.")
    written = 0
    with httpx.stream(
        "GET",
        url,
        follow_redirects=True,
        timeout=httpx.Timeout(30.0, read=120.0),
    ) as response:
        response.raise_for_status()
        total = int(response.headers.get("content-length") or 0)
        if total > MAX_DOWNLOAD:
            raise InstallError("O download é maior que o limite permitido.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("wb") as handle:
            for chunk in response.iter_bytes(CHUNK):
                if cancel.is_set():
                    raise InstallError("Instalação cancelada.")
                handle.write(chunk)
                written += len(chunk)
                if written > MAX_DOWNLOAD:
                    raise InstallError("O download é maior que o limite permitido.")
                progress("baixando", written, total)
    return written


def _extract(
    zip_path: Path,
    prefix: str,
    target: Path,
    readme_name: str | None,
    progress: Progress,
    cancel: threading.Event,
) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        bad = archive.testzip()
        if bad:
            raise InstallError(f"ZIP corrompido: {bad}")
        infos = archive.infolist()
        if len(infos) > MAX_FILES:
            raise InstallError("O ZIP tem arquivos demais.")
        selected: list[tuple[zipfile.ZipInfo, str]] = []
        total = 0
        for info in infos:
            if info.is_dir():
                continue
            rel = _safe_relative(info.filename, prefix)
            if rel is None:
                continue
            if Path(rel).suffix.lower() not in ALLOWED_SUFFIXES:
                continue
            selected.append((info, rel))
            total += info.file_size
        if not selected:
            raise InstallError("O ZIP não tem a pasta de runtime esperada.")
        if total > MAX_UNCOMPRESSED:
            raise InstallError("O modelo descompactado é maior que o limite.")
        done = 0
        for info, rel in selected:
            if cancel.is_set():
                raise InstallError("Instalação cancelada.")
            dest = (target / rel).resolve()
            if target.resolve() not in dest.parents:
                raise InstallError("O ZIP tentou gravar fora da pasta do modelo.")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, dest.open("wb") as output:
                shutil.copyfileobj(source, output, CHUNK)
            done += info.file_size
            progress("extraindo", done, total)
        if readme_name:
            try:
                readme = archive.getinfo(readme_name)
            except KeyError:
                readme = None
            if readme and not readme.is_dir():
                destination = target / "ReadMe.txt"
                with archive.open(readme) as source, destination.open("wb") as output:
                    shutil.copyfileobj(source, output, CHUNK)


def _write_sidecar(target: Path, entry: dict[str, Any]) -> None:
    sidecar = {
        "name": entry.get("name") or entry.get("folder") or target.name,
        "license": entry.get("license") or "",
        "source": entry.get("source") or "",
        "focus": entry.get("focus") or {},
        "expressions": entry.get("expressions") or {},
    }
    (target / "avatar.json").write_text(
        json.dumps(sidecar, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def install_model(
    model_id: str,
    *,
    variant: str | None = None,
    replace: bool = False,
    models_dir: Path | None = None,
    catalog_path: Path | None = None,
    zip_path: Path | None = None,
    progress: Progress | None = None,
    cancel: threading.Event | None = None,
) -> dict[str, Any]:
    """Instala um modelo a partir do ZIP oficial ou de um ZIP local (testes)."""
    progress = progress or (lambda *_: None)
    cancel = cancel or threading.Event()
    entry = _entry(model_id, catalog_path)
    download, prefix, readme, chosen = _download_spec(entry, variant)
    root = Path(models_dir or avatars.MODELS_DIR)
    folder = str(entry.get("folder") or entry.get("name") or model_id)
    if Path(folder).name != folder or folder in (".", ".."):
        raise InstallError("Pasta de modelo inválida no catálogo.")
    target = root / folder
    if root.resolve() not in target.resolve().parents:
        raise InstallError("Pasta de modelo fora de ui/models.")
    if target.exists() and not replace:
        raise InstallError(f"{entry.get('name') or model_id} já está instalado.")
    root.mkdir(parents=True, exist_ok=True)
    work = DATA_DIR / "tmp" / f"avatar-{uuid.uuid4().hex}"
    extract_dir = work / "extract"
    try:
        if zip_path is None:
            local_zip = work / "model.zip"
            _download(str(download.get("url") or ""), local_zip, progress, cancel)
        else:
            local_zip = Path(zip_path)
            if not local_zip.is_file():
                raise InstallError("ZIP local não encontrado.")
            progress("baixando", local_zip.stat().st_size, local_zip.stat().st_size)
        progress("extraindo", 0, 0)
        _extract(local_zip, prefix, extract_dir, readme, progress, cancel)
        model = _validate_model(extract_dir)
        _write_sidecar(extract_dir, entry)
        progress("instalando", 1, 1)
        if target.exists():
            backup = target.with_name(target.name + ".bak")
            shutil.rmtree(backup, ignore_errors=True)
            target.rename(backup)
            try:
                shutil.move(str(extract_dir), str(target))
            except Exception:
                if target.exists():
                    shutil.rmtree(target, ignore_errors=True)
                backup.rename(target)
                raise
            shutil.rmtree(backup, ignore_errors=True)
        else:
            shutil.move(str(extract_dir), str(target))
        progress("pronto", 1, 1)
        return {
            "model": model.name,
            "folder": target.name,
            "path": str(target),
            "variant": chosen,
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def start_install(
    model_id: str,
    *,
    variant: str | None = None,
    accept_terms: bool = False,
    replace: bool = False,
) -> dict[str, Any]:
    global _TASK
    if not accept_terms:
        raise InstallError(
            "É preciso ler e aceitar os termos da Live2D antes de baixar."
        )
    if JOB.get("running"):
        raise InstallError("Já existe uma instalação em andamento.")
    entry = _entry(model_id)
    _download_spec(entry, variant)
    _CANCEL.clear()
    _reset_job(model_id)
    _TASK = asyncio.create_task(
        _run_install(model_id, variant=variant, replace=replace)
    )
    return job_status()


async def _run_install(model_id: str, *, variant: str | None, replace: bool) -> None:
    try:
        result = await asyncio.to_thread(
            install_model,
            model_id,
            variant=variant,
            replace=replace,
            progress=_job_progress,
            cancel=_CANCEL,
        )
    except InstallError as exc:
        JOB.update(
            running=False,
            done=True,
            phase="erro",
            error=str(exc),
        )
    except Exception as exc:
        log.exception("falha ao instalar modelo %s", model_id)
        JOB.update(
            running=False,
            done=True,
            phase="erro",
            error=f"Falha ao instalar: {exc}",
        )
    else:
        JOB.update(
            running=False,
            done=True,
            phase="pronto",
            percent=100,
            error=None,
            result=result,
        )


def cancel_install() -> dict[str, Any]:
    if not JOB.get("running"):
        return job_status()
    _CANCEL.set()
    if _TASK is not None and not _TASK.done():
        _TASK.cancel()
    JOB.update(
        running=False,
        done=True,
        phase="cancelado",
        error="Instalação cancelada.",
    )
    return job_status()
