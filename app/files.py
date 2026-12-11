"""Arquivos locais: leitura/escrita de texto, CSV, planilhas, PDF, DOCX e áudio.

Tudo fica preso a uma lista de pastas permitidas (`files.roots`). O padrão é
`workspace/`, dentro do projeto. Nada é enviado para a nuvem por este módulo.
"""

from __future__ import annotations

import csv
import io
import os
import re
import shutil
import tempfile
import wave
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import stt as stt_service
from .config import ROOT, Settings

TEXT_EXT = {
    ".txt",
    ".md",
    ".markdown",
    ".json",
    ".jsonc",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".py",
    ".js",
    ".mjs",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".xml",
    ".log",
    ".sql",
    ".bat",
    ".cmd",
    ".ps1",
    ".sh",
    ".env",
    ".gitignore",
}
CSV_EXT = {".csv", ".tsv"}
SHEET_EXT = {".xlsx", ".xlsm"}
PDF_EXT = {".pdf"}
DOCX_EXT = {".docx"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".opus", ".flac", ".aac", ".wma", ".webm"}

SUPPORTED = "texto, CSV, XLSX, PDF, DOCX e áudio (MP3/WAV/OGG/M4A/FLAC)"

TABLE_ROWS = 200
TABLE_COLS = 30
TRASH_NAME = ".trash"


class FileError(RuntimeError):
    """Erro amigável para o usuário (caminho inválido, tipo não suportado etc.)."""


@dataclass
class FileResult:
    ok: bool
    path: str
    kind: str
    summary: str
    text: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "path": self.path,
            "kind": self.kind,
            "summary": self.summary,
            "text": self.text,
            "meta": self.meta,
            "truncated": self.truncated,
        }


def allowed_roots(settings: Settings) -> list[Path]:
    roots: list[Path] = []
    configured = list(settings.files.roots or ["workspace"])
    for raw in configured:
        path = Path(os.path.expanduser(str(raw)))
        if not path.is_absolute():
            path = ROOT / path
        path = path.resolve()
        if path.exists() and not path.is_dir():
            raise FileError(f"A raiz permitida não é uma pasta: {path}")
        path.mkdir(parents=True, exist_ok=True)
        roots.append(path)
    return roots


def workspace_root(settings: Settings) -> Path:
    roots = allowed_roots(settings)
    return roots[0]


def _label(path: Path, roots: list[Path]) -> str:
    for root in roots:
        try:
            return path.relative_to(root).as_posix()
        except ValueError:
            continue
    return str(path)


def resolve(settings: Settings, raw: str | Path, *, must_exist: bool = False) -> Path:
    """Resolve um caminho e garante que ele está dentro das raízes permitidas."""
    if not settings.files.enabled:
        raise FileError("As ferramentas de arquivo estão desativadas nas configurações.")
    raw_text = str(raw).strip().strip('"').strip("'")
    if not raw_text:
        return workspace_root(settings)
    if "\x00" in raw_text:
        raise FileError("Caminho inválido.")
    roots = allowed_roots(settings)
    candidate = Path(os.path.expanduser(raw_text))
    if not candidate.is_absolute():
        candidate = roots[0] / candidate
    candidate = candidate.resolve()
    if not any(candidate == root or candidate.is_relative_to(root) for root in roots):
        raise FileError(
            "Esse caminho fica fora das pastas permitidas. "
            f"Permitidas: {', '.join(str(r) for r in roots)}"
        )
    if must_exist and not candidate.exists():
        raise FileError(f"Não encontrei: {_label(candidate, roots)}")
    return candidate


def kind_of(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in TEXT_EXT:
        return "text"
    if suffix in CSV_EXT:
        return "csv"
    if suffix in SHEET_EXT:
        return "spreadsheet"
    if suffix in PDF_EXT:
        return "pdf"
    if suffix in DOCX_EXT:
        return "docx"
    if suffix in AUDIO_EXT:
        return "audio"
    return "unknown"


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\x00" in text:
            raise FileError("O arquivo parece ser binário.")
        return text
    raise FileError("Não consegui identificar a codificação do arquivo.")


def _limit(text: str, max_chars: int) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    return text[:max_chars] + f"\n\n[conteúdo cortado em {max_chars} caracteres]", True


def _cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value).replace("\r", " ").replace("\n", " ")
    return text.replace("|", "\\|")


def _markdown_table(rows: list[list[object]], max_rows: int, max_cols: int) -> str:
    if not rows:
        return "(vazia)"
    rows = rows[:max_rows]
    lines: list[str] = []
    header = rows[0][:max_cols]
    lines.append("| " + " | ".join(_cell(c) or " " for c in header) + " |")
    lines.append("|" + "|".join("---" for _ in header) + "|")
    for row in rows[1:]:
        cells = row[:max_cols]
        if len(cells) < len(header):
            cells = cells + [""] * (len(header) - len(cells))
        lines.append("| " + " | ".join(_cell(c) or " " for c in cells) + " |")
    return "\n".join(lines)


def _csv_rows(text: str, max_rows: int) -> tuple[list[list[str]], int]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = "\t" if "\t" in sample else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows: list[list[str]] = []
    for index, row in enumerate(reader):
        if index >= max_rows:
            break
        rows.append(row)
    return rows, len(rows)


def _read_spreadsheet(path: Path, max_rows: int, max_cols: int) -> tuple[str, dict[str, Any]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise FileError(
            "Para ler XLSX instale openpyxl: pip install openpyxl"
        ) from exc
    wb = load_workbook(path, read_only=True, data_only=True)
    parts: list[str] = []
    sheets: list[dict[str, Any]] = []
    try:
        for sheet in wb.worksheets:
            rows = []
            for row in sheet.iter_rows(
                min_row=1, max_row=max_rows, max_col=max_cols, values_only=True
            ):
                rows.append(list(row))
            sheets.append(
                {
                    "name": sheet.title,
                    "rows": sheet.max_row,
                    "cols": sheet.max_column,
                }
            )
            parts.append(
                f"## {sheet.title} ({sheet.max_row} linhas × {sheet.max_column} colunas)\n"
                + _markdown_table(rows, max_rows, max_cols)
            )
    finally:
        wb.close()
    return "\n\n".join(parts), {"sheets": sheets}


_ocr_engine_instance: Any = None
_ocr_error: str | None = None


def ocr_available() -> bool:
    """OCR local (rapidocr + pypdfium2) opcional, sem PyTorch."""
    try:
        import pypdfium2  # noqa: F401
        import rapidocr  # noqa: F401
    except ImportError:
        return False
    return True


def _ocr_engine():
    global _ocr_engine_instance, _ocr_error
    if _ocr_engine_instance is not None:
        return _ocr_engine_instance
    try:
        from rapidocr import RapidOCR

        _ocr_engine_instance = RapidOCR()
    except Exception as exc:
        _ocr_error = str(exc)
        raise FileError(f"OCR indisponível: {exc}") from exc
    return _ocr_engine_instance


def _ocr_image(image: Any) -> str:
    import numpy as np

    result = _ocr_engine()(np.asarray(image))
    texts = getattr(result, "txts", None) or ()
    return "\n".join(str(text).strip() for text in texts if str(text).strip())


def _ocr_pdf(path: Path, max_pages: int) -> tuple[str, int]:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(path))
    parts: list[str] = []
    used = 0
    try:
        total = len(document)
        for index in range(min(total, max(1, max_pages))):
            page = document[index]
            try:
                image = page.render(scale=2.2).to_pil().convert("RGB")
            finally:
                page.close()
            text = _ocr_image(image)
            used += 1
            if text:
                parts.append(f"## Página {index + 1} (OCR)\n{text}")
    finally:
        document.close()
    return "\n\n".join(parts), used


def _read_pdf(
    settings: Settings, path: Path, max_chars: int
) -> tuple[str, dict[str, Any]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise FileError("Para ler PDF instale pypdf: pip install pypdf") from exc
    reader = PdfReader(str(path))
    parts: list[str] = []
    total = 0
    pages = 0
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001 - PDFs quebrados não devem derrubar tudo
            text = ""
        if text.strip():
            parts.append(f"## Página {number}\n{text.strip()}")
            total += len(text)
            pages += 1
        if total >= max_chars:
            break

    text = "\n\n".join(parts)
    meta: dict[str, Any] = {"pages": len(reader.pages), "pages_with_text": pages}

    # PDF escaneado (sem camada de texto): tenta OCR local nas primeiras páginas.
    if total < 40 and settings.files.ocr and ocr_available():
        try:
            ocr_text, used = _ocr_pdf(path, settings.files.max_ocr_pages)
        except Exception as exc:  # noqa: BLE001 - OCR é um extra
            meta["ocr"] = False
            meta["ocr_error"] = str(exc)
            ocr_text = ""
        else:
            meta["ocr"] = bool(ocr_text.strip())
            meta["ocr_pages"] = used
            if ocr_text.strip():
                text = (text + "\n\n" + ocr_text).strip() if text.strip() else ocr_text

    if not text.strip():
        if settings.files.ocr and ocr_available():
            message = "(nenhum texto extraído — o OCR não encontrou texto legível)"
        elif settings.files.ocr:
            message = "(nenhum texto extraído — instale rapidocr para ler PDFs escaneados)"
        else:
            message = "(nenhum texto extraído — talvez seja um PDF escaneado)"
        return message, meta
    return text, meta


def _read_docx(path: Path) -> tuple[str, dict[str, Any]]:
    try:
        import docx
    except ImportError as exc:
        raise FileError("Para ler DOCX instale python-docx: pip install python-docx") from exc
    document = docx.Document(str(path))
    parts: list[str] = []
    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            parts.append(paragraph.text.strip())
    for index, table in enumerate(document.tables, start=1):
        rows = [[cell.text for cell in row.cells] for row in table.rows]
        parts.append(f"## Tabela {index}\n" + _markdown_table(rows, 40, 12))
    return "\n\n".join(parts) or "(documento vazio)", {
        "paragraphs": len(document.paragraphs),
        "tables": len(document.tables),
    }


def _wav_stats(path: Path) -> dict[str, Any]:
    try:
        import numpy as np

        with wave.open(str(path), "rb") as wav:
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            rate = wav.getframerate()
            frames = min(wav.getnframes(), rate * 90)
            raw = wav.readframes(frames)
        if width != 2:
            return {"sample_rate": rate, "channels": channels}
        data = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
        if not data.size:
            return {"sample_rate": rate, "channels": channels}
        return {
            "sample_rate": rate,
            "channels": channels,
            "rms": round(float((data**2).mean() ** 0.5), 4),
            "peak": round(float(abs(data).max()), 4),
        }
    except Exception:  # noqa: BLE001 - metadados extras são opcionais
        return {}


def analyze_audio(settings: Settings, path: Path) -> FileResult:
    size_mb = path.stat().st_size / (1024 * 1024)
    limit_mb = max(1, int(settings.files.max_audio_mb))
    if size_mb > limit_mb:
        raise FileError(f"Áudio grande demais ({size_mb:.1f} MB; limite {limit_mb} MB).")

    meta: dict[str, Any] = {
        "size_mb": round(size_mb, 2),
        "extension": path.suffix.lower(),
        **_wav_stats(path),
    }
    if not stt_service.available() or not settings.stt.enabled:
        return FileResult(
            ok=True,
            path=str(path),
            kind="audio",
            summary=(
                f"O áudio {path.name} tem {size_mb:.1f} MB. "
                "Para transcrever, instale o faster-whisper (requirements-stt.txt)."
            ),
            text="",
            meta=meta,
        )
    try:
        details = stt_service.transcribe_details(settings, path)
    except Exception as exc:
        raise FileError(f"Não consegui transcrever o áudio: {exc}") from exc
    meta.update(
        {
            "language": details.get("language"),
            "duration": details.get("duration"),
            "segments": details.get("segments", [])[:200],
        }
    )
    transcript = details.get("text", "").strip()
    duration = details.get("duration") or 0
    summary = (
        f"Analisei {path.name} ({duration:.1f}s). "
        + (f"Transcrição: {transcript[:240]}" if transcript else "Não encontrei fala.")
    )
    return FileResult(
        ok=True,
        path=str(path),
        kind="audio",
        summary=summary,
        text=transcript,
        meta=meta,
    )


def _read_samples(path: Path, max_seconds: float = 120.0) -> tuple[Any, float]:
    """Lê amostras mono normalizadas (−1..1) e a duração do áudio."""
    import numpy as np

    try:
        with wave.open(str(path), "rb") as wav:
            channels = wav.getnchannels()
            width = wav.getsampwidth()
            rate = wav.getframerate() or 1
            frames = wav.getnframes()
            raw = wav.readframes(min(frames, int(rate * max_seconds)))
        duration = frames / rate
    except (wave.Error, EOFError, OSError):
        try:
            from faster_whisper.audio import decode_audio

            data = np.asarray(decode_audio(str(path), sampling_rate=16000), dtype="float32")
            return data, float(len(data)) / 16000.0
        except Exception:  # noqa: BLE001 - formato sem decodificador disponível
            return None, 0.0

    if width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
    elif width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype("float32") - 128.0) / 128.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype("float32") / 2147483648.0
    else:
        return None, duration
    if channels > 1 and data.size:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, duration


def audio_waveform(
    settings: Settings, raw: str | Path, buckets: int = 480
) -> dict[str, Any]:
    """Picos normalizados para desenhar a forma de onda no navegador."""
    path = resolve(settings, raw, must_exist=True)
    if kind_of(path) != "audio":
        raise FileError("A forma de onda só existe para arquivos de áudio.")
    if path.stat().st_size > max(1, int(settings.files.max_audio_mb)) * 1024 * 1024:
        raise FileError("Áudio grande demais para gerar a forma de onda.")
    try:
        import numpy as np
    except ImportError:
        return {
            "path": _label(path, allowed_roots(settings)),
            "peaks": [],
            "duration": 0,
            "available": False,
        }
    samples, duration = _read_samples(path)
    if samples is None or getattr(samples, "size", 0) == 0:
        return {
            "path": _label(path, allowed_roots(settings)),
            "peaks": [],
            "duration": round(duration, 2),
            "available": False,
        }
    buckets = max(32, min(int(buckets), 1200))
    per_bucket = max(1, int(samples.size) // buckets)
    usable = samples[: per_bucket * buckets]
    peaks = np.abs(usable).reshape(buckets, per_bucket).max(axis=1)
    top = float(peaks.max()) or 1.0
    peaks = peaks / top
    return {
        "path": _label(path, allowed_roots(settings)),
        "peaks": [round(float(value), 3) for value in peaks],
        "duration": round(duration, 2),
        "available": True,
    }


def media_file(settings: Settings, raw: str | Path) -> Path:
    """Caminho validado para o navegador tocar/baixar (sem sair do sandbox)."""
    path = resolve(settings, raw, must_exist=True)
    if not path.is_file():
        raise FileError(f"{path.name} não é um arquivo.")
    return path


def read_raw(settings: Settings, raw: str | Path) -> dict[str, Any]:
    """Devolve o texto exato de um arquivo de texto/CSV (para o editor)."""
    path = resolve(settings, raw, must_exist=True)
    if not path.is_file():
        raise FileError(f"{path.name} não é um arquivo.")
    kind = kind_of(path)
    if kind not in ("text", "csv"):
        raise FileError("Edição de texto só é suportada em arquivos de texto e CSV.")
    limit = max(1024, int(settings.files.max_read_kb) * 1024)
    if path.stat().st_size > limit * 4:
        raise FileError(f"Arquivo grande demais para editar (limite {settings.files.max_read_kb} KB).")
    text, truncated = _limit(_decode(path.read_bytes()), limit)
    return {
        "path": str(path),
        "label": _label(path, allowed_roots(settings)),
        "kind": kind,
        "text": text,
        "truncated": truncated,
        "size": path.stat().st_size,
        "modified": path.stat().st_mtime,
    }


def read_file(settings: Settings, raw: str | Path) -> FileResult:
    path = resolve(settings, raw, must_exist=True)
    if not path.is_file():
        raise FileError(f"{path.name} não é um arquivo.")
    max_chars = max(1024, int(settings.files.max_read_kb) * 1024)
    max_rows = 60
    max_cols = 14
    kind = kind_of(path)
    meta: dict[str, Any] = {"size": path.stat().st_size, "modified": path.stat().st_mtime}

    if kind == "audio":
        result = analyze_audio(settings, path)
        result.path = str(path)
        return result

    if kind == "spreadsheet":
        text, extra = _read_spreadsheet(path, max_rows, max_cols)
        meta.update(extra)
    elif kind == "pdf":
        text, extra = _read_pdf(settings, path, max_chars)
        meta.update(extra)
    elif kind == "docx":
        text, extra = _read_docx(path)
        meta.update(extra)
    elif kind == "csv":
        content = _decode(path.read_bytes())
        rows, count = _csv_rows(content, max_rows)
        text = _markdown_table(rows, max_rows, max_cols)
        meta.update({"rows_preview": count, "delimiter": "auto"})
    else:
        if path.stat().st_size > max_chars * 4:
            raise FileError(
                f"Arquivo grande demais ({path.stat().st_size} bytes; "
                f"limite {settings.files.max_read_kb} KB)."
            )
        content = _decode(path.read_bytes())
        text = content
        meta["lines"] = content.count("\n") + (1 if content else 0)

    text, truncated = _limit(text, max_chars)
    summary = f"Li {_label(path, allowed_roots(settings))} ({kind}, {path.stat().st_size} bytes)."
    return FileResult(
        ok=True,
        path=str(path),
        kind=kind,
        summary=summary,
        text=text,
        meta=meta,
        truncated=truncated,
    )


def _json_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    return str(value)


def read_table(settings: Settings, raw: str | Path, sheet: str = "") -> dict[str, Any]:
    """Estrutura de uma tabela para a grade editável da interface."""
    path = resolve(settings, raw, must_exist=True)
    kind = kind_of(path)
    if kind not in ("csv", "spreadsheet"):
        raise FileError("Só abro tabelas em CSV ou XLSX.")
    roots = allowed_roots(settings)
    common = {
        "path": _label(path, roots),
        "absolute": str(path),
        "max_rows": TABLE_ROWS,
        "max_cols": TABLE_COLS,
    }

    if kind == "csv":
        content = _decode(path.read_bytes())
        rows, _ = _csv_rows(content, TABLE_ROWS)
        total_lines = content.count("\n") + (1 if content else 0)
        cols = min(max((len(row) for row in rows), default=0) or 1, TABLE_COLS)
        rows = [row[:TABLE_COLS] for row in rows]
        return {
            **common,
            "kind": "csv",
            "sheet": "CSV",
            "sheets": [{"name": "CSV", "rows": total_lines, "cols": cols}],
            "rows": rows,
            "total_rows": total_lines,
            "total_cols": cols,
            "truncated": total_lines > len(rows),
        }

    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise FileError("Para ler XLSX instale openpyxl: pip install openpyxl") from exc

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        names = list(wb.sheetnames)
        chosen = sheet if sheet in names else (names[0] if names else "")
        if not chosen:
            return {
                **common,
                "kind": "spreadsheet",
                "sheet": "",
                "sheets": [],
                "rows": [],
                "total_rows": 0,
                "total_cols": 0,
                "truncated": False,
            }
        ws = wb[chosen]
        total_rows = int(ws.max_row or 0)
        total_cols = int(ws.max_column or 0)
        rows: list[list[Any]] = []
        for row in ws.iter_rows(
            min_row=1,
            max_row=min(total_rows or TABLE_ROWS, TABLE_ROWS),
            max_col=min(total_cols or TABLE_COLS, TABLE_COLS),
            values_only=True,
        ):
            rows.append([_json_cell(value) for value in row])
        sheets = [
            {
                "name": name,
                "rows": int(wb[name].max_row or 0),
                "cols": int(wb[name].max_column or 0),
            }
            for name in names
        ]
        return {
            **common,
            "kind": "spreadsheet",
            "sheet": chosen,
            "sheets": sheets,
            "rows": rows,
            "total_rows": total_rows,
            "total_cols": total_cols,
            "truncated": total_rows > TABLE_ROWS or total_cols > TABLE_COLS,
            "editable": path.suffix.lower() != ".xlsm",
        }
    finally:
        wb.close()


def write_sheet(
    settings: Settings,
    raw: str | Path,
    rows: list[list[Any]],
    *,
    sheet: str = "",
) -> FileResult:
    """Grava a grade inteira em uma aba, preservando as outras abas."""
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    path = resolve(settings, raw)
    kind = kind_of(path)
    if kind == "csv":
        return write_table(settings, path, rows, append=False)
    if kind != "spreadsheet":
        raise FileError("Só salvo tabelas em CSV ou XLSX.")
    if path.suffix.lower() == ".xlsm":
        raise FileError("Não edito .xlsm para não perder macros. Salve como .xlsx.")
    rows = [list(row) for row in rows if any(str(cell).strip() for cell in row)]
    try:
        from openpyxl import Workbook, load_workbook
    except ImportError as exc:
        raise FileError("Para editar XLSX instale openpyxl: pip install openpyxl") from exc

    name = (sheet or "Planilha1").strip()[:31] or "Planilha1"
    if path.exists():
        wb = load_workbook(path)
    else:
        wb = Workbook()
        wb.active.title = name
    ws = wb[name] if name in wb.sheetnames else wb.create_sheet(name)

    width = max((len(row) for row in rows), default=0)
    for row in ws.iter_rows(
        min_row=1,
        max_row=max(int(ws.max_row or 0), len(rows), 1),
        max_col=max(int(ws.max_column or 0), width, 1),
    ):
        for cell in row:
            try:
                cell.value = None
            except AttributeError:
                pass  # células mescladas
    for row_index, values in enumerate(rows, start=1):
        for col_index, value in enumerate(values, start=1):
            try:
                ws.cell(row=row_index, column=col_index).value = (
                    _parse_value(str(value)) if isinstance(value, str) else value
                )
            except AttributeError:
                pass
    wb.save(path)
    return FileResult(
        ok=True,
        path=str(path),
        kind=kind,
        summary=f"Salvei a aba {ws.title} de {path.name} ({len(rows)} linhas).",
        meta={"rows": len(rows), "sheet": ws.title, "cols": width},
    )


def list_dir(settings: Settings, raw: str | Path = ".") -> dict[str, Any]:
    path = resolve(settings, raw, must_exist=True)
    if not path.is_dir():
        raise FileError(f"{path.name} não é uma pasta.")
    roots = allowed_roots(settings)
    entries: list[dict[str, Any]] = []
    for child in sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if child.name == TRASH_NAME:
            continue  # lixeira só aparece no botão próprio
        try:
            stat = child.stat()
        except OSError:
            continue
        kind = "dir" if child.is_dir() else kind_of(child)
        entries.append(
            {
                "name": child.name,
                "path": _label(child, roots),
                "kind": kind,
                "is_dir": child.is_dir(),
                "size": 0 if child.is_dir() else stat.st_size,
                "modified": stat.st_mtime,
            }
        )
        if len(entries) >= 300:
            break
    return {
        "path": _label(path, roots),
        "absolute": str(path),
        "entries": entries,
        "roots": [str(r) for r in roots],
    }


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, dir=path.parent) as tmp:
            handle = tmp
            tmp.write(data)
        os.replace(handle.name, path)
    except Exception:
        if handle is not None:
            try:
                os.unlink(handle.name)
            except OSError:
                pass
        raise


def save_upload(
    settings: Settings,
    folder: str | Path,
    filename: str,
    data: bytes,
    *,
    overwrite: bool = False,
) -> FileResult:
    """Salva um arquivo enviado pelo navegador dentro das pastas permitidas."""
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    limit = max(1, int(getattr(settings.files, "max_upload_mb", 25))) * 1024 * 1024
    if len(data) > limit:
        raise FileError(f"Arquivo grande demais (limite {settings.files.max_upload_mb} MB).")
    safe = Path(str(filename).replace("\\", "/")).name.strip()
    if not safe or safe in (".", ".."):
        raise FileError("Nome de arquivo inválido.")
    base = resolve(settings, folder or ".")
    if not base.is_dir():
        raise FileError(f"{base.name} não é uma pasta.")
    target = resolve(settings, base / safe)
    if target.exists() and not overwrite:
        raise FileError(f"Já existe um arquivo chamado {safe} nessa pasta.")
    _atomic_write(target, data)
    return FileResult(
        ok=True,
        path=str(target),
        kind=kind_of(target),
        summary=f"Enviei {safe} ({len(data)} bytes).",
        meta={"size": len(data), "mime": ""},
    )


def new_folder(settings: Settings, raw: str | Path) -> dict[str, Any]:
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    path = resolve(settings, raw)
    if path.exists():
        raise FileError(f"Já existe algo chamado {path.name}.")
    path.mkdir(parents=True, exist_ok=False)
    return {"ok": True, "path": _label(path, allowed_roots(settings)), "absolute": str(path)}


def _trash_dir(path: Path, roots: list[Path]) -> Path:
    root = roots[0]
    for candidate in roots:
        if (path == candidate or path.is_relative_to(candidate)) and len(
            str(candidate)
        ) >= len(str(root)):
            root = candidate
    return root / TRASH_NAME


def rename_entry(settings: Settings, raw: str | Path, new_name: str) -> dict[str, Any]:
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    path = resolve(settings, raw, must_exist=True)
    roots = allowed_roots(settings)
    if path in roots:
        raise FileError("Não posso renomear uma pasta raiz.")
    name = str(new_name).strip().replace("\\", "/")
    if not name or "/" in name or name in (".", ".."):
        raise FileError("Nome inválido (use apenas o nome, sem barras).")
    if "\x00" in name:
        raise FileError("Nome inválido.")
    target = resolve(settings, path.parent / name)
    if target.exists():
        raise FileError(f"Já existe algo chamado {name}.")
    path.rename(target)
    return {
        "ok": True,
        "path": _label(target, roots),
        "absolute": str(target),
        "old": _label(path, roots),
    }


def move_entry(settings: Settings, raw: str | Path, folder: str | Path) -> dict[str, Any]:
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    path = resolve(settings, raw, must_exist=True)
    roots = allowed_roots(settings)
    if path in roots:
        raise FileError("Não posso mover uma pasta raiz.")
    destination = resolve(settings, folder or ".", must_exist=True)
    if not destination.is_dir():
        raise FileError(f"{destination.name} não é uma pasta.")
    if destination == path.parent:
        raise FileError("O item já está nessa pasta.")
    target = resolve(settings, destination / path.name)
    if target.exists():
        raise FileError(f"Já existe algo chamado {path.name} em {_label(destination, roots)}.")
    shutil.move(str(path), str(target))
    return {
        "ok": True,
        "path": _label(target, roots),
        "absolute": str(target),
        "old": _label(path, roots),
    }


def delete_entry(settings: Settings, raw: str | Path) -> dict[str, Any]:
    """Move para a lixeira local (`workspace/.trash`) em vez de apagar de vez."""
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    path = resolve(settings, raw, must_exist=True)
    roots = allowed_roots(settings)
    if path in roots:
        raise FileError("Não posso apagar uma pasta raiz.")
    if path.name == TRASH_NAME or TRASH_NAME in path.parts:
        raise FileError("Esse item já está na lixeira.")
    trash = _trash_dir(path, roots)
    trash.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = trash / f"{stamp}__{path.name}"
    counter = 1
    while target.exists():
        counter += 1
        target = trash / f"{stamp}-{counter}__{path.name}"
    shutil.move(str(path), str(target))
    return {
        "ok": True,
        "name": path.name,
        "path": _label(path, roots),
        "trash": _label(target, roots),
    }


def restore_entry(
    settings: Settings, raw: str | Path, target_folder: str | Path = "."
) -> dict[str, Any]:
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    path = resolve(settings, raw, must_exist=True)
    roots = allowed_roots(settings)
    if TRASH_NAME not in path.parts:
        raise FileError("Só posso restaurar itens que estão na lixeira.")
    original = path.name.split("__", 1)[1] if "__" in path.name else path.name
    folder = resolve(settings, target_folder or ".", must_exist=True)
    if not folder.is_dir():
        raise FileError("O destino da restauração não é uma pasta.")
    target = resolve(settings, folder / original)
    if target.exists():
        raise FileError(f"Já existe {original} em {_label(folder, roots)}.")
    shutil.move(str(path), str(target))
    return {"ok": True, "path": _label(target, roots), "absolute": str(target)}


def list_trash(settings: Settings) -> dict[str, Any]:
    roots = allowed_roots(settings)
    entries: list[dict[str, Any]] = []
    for root in roots:
        trash = root / TRASH_NAME
        if not trash.is_dir():
            continue
        for child in sorted(trash.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if child.name.startswith("."):
                continue
            try:
                stat = child.stat()
            except OSError:
                continue
            original = child.name.split("__", 1)[1] if "__" in child.name else child.name
            entries.append(
                {
                    "name": original,
                    "path": _label(child, roots),
                    "kind": "dir" if child.is_dir() else kind_of(child),
                    "is_dir": child.is_dir(),
                    "size": 0 if child.is_dir() else stat.st_size,
                    "modified": stat.st_mtime,
                    "trash": True,
                }
            )
    return {"entries": entries, "roots": [str(root) for root in roots]}


def recent_entries(
    settings: Settings, raw: str | Path = ".", since: float = 0, limit: int = 60
) -> dict[str, Any]:
    """Arquivos modificados depois de `since` (epoch), para 'observar' a pasta."""
    base = resolve(settings, raw, must_exist=True)
    if not base.is_dir():
        base = base.parent
    roots = allowed_roots(settings)
    skip_dirs = {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache", TRASH_NAME}
    found: list[dict[str, Any]] = []
    for folder, dirs, names in os.walk(base):
        dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
        for name in names:
            path = Path(folder) / name
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_mtime <= since:
                continue
            found.append(
                {
                    "name": name,
                    "path": _label(path, roots),
                    "kind": kind_of(path),
                    "is_dir": False,
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                }
            )
    found.sort(key=lambda item: item["modified"], reverse=True)
    return {
        "path": _label(base, roots),
        "entries": found[:limit],
        "since": since,
        "count": len(found),
    }


def _text_bytes(text: str, max_kb: int) -> bytes:
    data = text.encode("utf-8")
    if len(data) > max(1, max_kb) * 1024:
        raise FileError(f"Conteúdo grande demais (limite {max_kb} KB).")
    return data


def _parse_value(raw: str) -> Any:
    text = raw.strip()
    if not text:
        return ""
    if re.fullmatch(r"-?\d+", text):
        try:
            return int(text)
        except ValueError:
            return text
    if re.fullmatch(r"-?\d+[.,]\d+", text):
        try:
            return float(text.replace(",", "."))
        except ValueError:
            return text
    lowered = text.lower()
    if lowered in ("true", "verdadeiro", "sim"):
        return True
    if lowered in ("false", "falso", "não", "nao"):
        return False
    return text


def write_file(
    settings: Settings, raw: str | Path, content: str, *, append: bool = False
) -> FileResult:
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    path = resolve(settings, raw)
    if not path.suffix:
        path = path.with_suffix(".txt")
    kind = kind_of(path)
    if kind == "spreadsheet":
        raise FileError("Para planilhas use escrita de tabela/célula, não texto puro.")
    if kind in ("pdf", "docx", "audio", "unknown"):
        raise FileError(
            f"Não sei escrever arquivos do tipo {path.suffix or '(sem extensão)'}. "
            f"Suportado para escrita: texto, CSV e XLSX."
        )
    data = _text_bytes(content, settings.files.max_write_kb)
    if append and path.exists():
        with path.open("ab") as handle:
            handle.write(data)
    else:
        _atomic_write(path, data)
    action = "Acrescentei" if append else "Salvei"
    return FileResult(
        ok=True,
        path=str(path),
        kind=kind,
        summary=f"{action} {_label(path, allowed_roots(settings))} ({len(data)} bytes).",
        text=content,
        meta={"size": path.stat().st_size, "appended": append},
    )


def replace_in_file(
    settings: Settings, raw: str | Path, old: str, new: str, count: int = 1
) -> FileResult:
    path = resolve(settings, raw, must_exist=True)
    if kind_of(path) not in ("text", "csv"):
        raise FileError("Só sei substituir texto em arquivos de texto/CSV.")
    text = _decode(path.read_bytes())
    found = text.count(old)
    if not found:
        raise FileError(f"Não encontrei {old!r} em {path.name}.")
    limit = found if count <= 0 else min(count, found)
    updated = text.replace(old, new, limit)
    _atomic_write(path, _text_bytes(updated, settings.files.max_write_kb))
    return FileResult(
        ok=True,
        path=str(path),
        kind=kind_of(path),
        summary=f"Substituí {limit} ocorrência(s) em {path.name}.",
        text=updated,
        meta={"replacements": limit, "found": found},
    )


def write_table(
    settings: Settings,
    raw: str | Path,
    rows: list[list[Any]],
    *,
    sheet: str = "Planilha1",
    append: bool = False,
) -> FileResult:
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    path = resolve(settings, raw)
    if not path.suffix:
        path = path.with_suffix(".csv")
    kind = kind_of(path)
    if kind == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter="\t" if path.suffix == ".tsv" else ",")
        if append and path.exists():
            existing = _decode(path.read_bytes())
            buffer.write(existing)
            if existing and not existing.endswith("\n"):
                buffer.write("\n")
        writer.writerows(rows)
        _atomic_write(path, _text_bytes(buffer.getvalue(), settings.files.max_write_kb))
    elif kind == "spreadsheet":
        try:
            from openpyxl import Workbook, load_workbook
        except ImportError as exc:
            raise FileError("Para escrever XLSX instale openpyxl: pip install openpyxl") from exc
        if append and path.exists():
            wb = load_workbook(path)
            ws = wb[sheet] if sheet in wb.sheetnames else wb.create_sheet(sheet)
        else:
            wb = Workbook()
            ws = wb.active
            ws.title = sheet
        for row in rows:
            ws.append([_parse_value(str(cell)) for cell in row])
        wb.save(path)
    else:
        raise FileError("Tabelas só são suportadas em CSV e XLSX.")
    return FileResult(
        ok=True,
        path=str(path),
        kind=kind,
        summary=f"Gravei {len(rows)} linha(s) em {path.name}.",
        meta={"rows": len(rows), "sheet": sheet, "appended": append},
    )


def set_cell(
    settings: Settings,
    raw: str | Path,
    cell: str,
    value: Any,
    *,
    sheet: str | None = None,
) -> FileResult:
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    if not re.fullmatch(r"[A-Za-z]{1,3}[1-9][0-9]{0,6}", cell.strip()):
        raise FileError(f"Célula inválida: {cell!r}. Use algo como A1 ou C12.")
    path = resolve(settings, raw)
    if kind_of(path) != "spreadsheet":
        raise FileError("Células só são suportadas em planilhas XLSX.")
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise FileError("Para editar XLSX instale openpyxl: pip install openpyxl") from exc
    if path.exists():
        wb = load_workbook(path)
        ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.active
    else:
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        if sheet:
            ws.title = sheet
    ws[cell.upper()] = _parse_value(str(value))
    wb.save(path)
    return FileResult(
        ok=True,
        path=str(path),
        kind="spreadsheet",
        summary=f"Defini {cell.upper()} = {value} em {path.name}.",
        meta={"cell": cell.upper(), "value": value, "sheet": ws.title},
    )


def append_row(
    settings: Settings,
    raw: str | Path,
    values: list[Any],
    *,
    sheet: str | None = None,
) -> FileResult:
    if not settings.files.allow_write:
        raise FileError("Escrita desativada nas configurações (files.allow_write).")
    path = resolve(settings, raw)
    kind = kind_of(path)
    if kind == "csv":
        return write_table(settings, path, [values], append=True)
    if kind == "spreadsheet":
        return write_table(
            settings, path, [values], sheet=sheet or "Planilha1", append=True
        )
    raise FileError("Linhas só são suportadas em CSV e XLSX.")


def search_files(
    settings: Settings, query: str, raw: str | Path = ".", limit: int = 50
) -> dict[str, Any]:
    query = query.strip()
    if not query:
        raise FileError("Diga o que devo procurar.")
    base = resolve(settings, raw, must_exist=True)
    if not base.is_dir():
        base = base.parent
    roots = allowed_roots(settings)
    max_bytes = max(1024, int(settings.files.max_read_kb) * 1024)
    skip_dirs = {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache"}
    matches: list[dict[str, Any]] = []
    haystack = query.lower()
    for folder, dirs, names in os.walk(base):
        dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
        for name in names:
            path = Path(folder) / name
            if kind_of(path) not in ("text", "csv"):
                continue
            try:
                if path.stat().st_size > max_bytes:
                    continue
                text = _decode(path.read_bytes())
            except (OSError, FileError):
                continue
            if haystack in text.lower():
                for number, line in enumerate(text.splitlines(), start=1):
                    if haystack in line.lower():
                        matches.append(
                            {
                                "path": _label(path, roots),
                                "line": number,
                                "text": line.strip()[:240],
                            }
                        )
                        if len(matches) >= limit:
                            break
            if len(matches) >= limit:
                break
        if len(matches) >= limit:
            break
    return {"query": query, "path": _label(base, roots), "matches": matches}


def file_info(settings: Settings, raw: str | Path) -> dict[str, Any]:
    path = resolve(settings, raw, must_exist=True)
    stat = path.stat()
    return {
        "path": _label(path, allowed_roots(settings)),
        "absolute": str(path),
        "kind": "dir" if path.is_dir() else kind_of(path),
        "size": stat.st_size,
        "modified": stat.st_mtime,
    }
