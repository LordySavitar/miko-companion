import struct
import wave
from pathlib import Path

import pytest

from app import files
from app.config import Settings


@pytest.fixture()
def settings(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    cfg = Settings()
    cfg.files.roots = [str(workspace)]
    return cfg


def test_write_read_and_search_text(settings):
    result = files.write_file(settings, "nota.txt", "Oi, gosto de pizza e café.")
    assert result.ok
    read = files.read_file(settings, "nota.txt")
    assert "pizza" in read.text
    found = files.search_files(settings, "pizza")
    assert found["matches"][0]["path"] == "nota.txt"
    assert found["matches"][0]["line"] == 1


def test_append_and_replace_text(settings):
    files.write_file(settings, "diario.txt", "primeira linha\n")
    files.write_file(settings, "diario.txt", "segunda linha\n", append=True)
    assert "segunda" in files.read_file(settings, "diario.txt").text
    replaced = files.replace_in_file(settings, "diario.txt", "segunda", "terceira")
    assert replaced.meta["replacements"] == 1
    assert "terceira" in files.read_file(settings, "diario.txt").text


def test_csv_table_and_cell(settings):
    result = files.write_table(
        settings, "gastos.csv", [["item", "valor"], ["café", 12], ["pão", 5]]
    )
    assert result.ok
    text = files.read_file(settings, "gastos.csv").text
    assert "café" in text and "12" in text

    files.append_row(settings, "gastos.csv", ["leite", 7])
    assert "leite" in files.read_file(settings, "gastos.csv").text


def test_xlsx_roundtrip(settings):
    files.write_table(settings, "planilha.xlsx", [["nome", "idade"], ["Ana", 30]])
    files.set_cell(settings, "planilha.xlsx", "B3", "31")
    read = files.read_file(settings, "planilha.xlsx")
    assert "Ana" in read.text
    assert read.meta["sheets"][0]["name"] == "Planilha1"
    assert read.meta["sheets"][0]["rows"] >= 3


def test_paths_cannot_escape_workspace(settings):
    with pytest.raises(files.FileError):
        files.write_file(settings, "../fora.txt", "não pode")
    with pytest.raises(files.FileError):
        files.read_file(settings, "C:/Windows/win.ini")


def test_upload_and_new_folder(settings):
    folder = files.new_folder(settings, "docs")
    assert folder["ok"]
    result = files.save_upload(settings, "docs", "texto.txt", b"conteudo")
    assert result.ok
    assert "conteudo" in files.read_file(settings, "docs/texto.txt").text
    with pytest.raises(files.FileError):
        files.save_upload(settings, "docs", "texto.txt", b"outro")


def test_docx_and_pdf_readers(settings):
    import docx
    from pypdf import PdfWriter

    root = Path(settings.files.roots[0])
    document = docx.Document()
    document.add_paragraph("Olá, este é um documento de teste.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "nome"
    table.cell(0, 1).text = "Miko"
    document.save(root / "doc.docx")

    read_docx = files.read_file(settings, "doc.docx")
    assert read_docx.kind == "docx"
    assert "documento de teste" in read_docx.text
    assert "Miko" in read_docx.text

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with (root / "vazio.pdf").open("wb") as handle:
        writer.write(handle)
    read_pdf = files.read_file(settings, "vazio.pdf")
    assert read_pdf.kind == "pdf"
    assert read_pdf.meta["pages"] == 1


def test_read_raw_returns_exact_text(settings):
    files.write_file(settings, "exato.txt", "linha 1\nlinha 2\n")
    raw = files.read_raw(settings, "exato.txt")
    assert raw["text"] == "linha 1\nlinha 2\n"
    assert raw["label"] == "exato.txt"


def test_audio_metadata_without_stt(settings, monkeypatch):
    path = Path(settings.files.roots[0]) / "tom.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        frames = b"".join(struct.pack("<h", 1000) for _ in range(1600))
        wav.writeframes(frames)
    monkeypatch.setattr(files.stt_service, "available", lambda: False)
    result = files.read_file(settings, str(path))
    assert result.kind == "audio"
    assert result.meta["sample_rate"] == 16000
    assert result.meta["size_mb"] >= 0


def test_read_table_and_write_sheet_keep_other_sheets(settings):
    files.write_table(
        settings, "notas.xlsx", [["nome", "nota"], ["Ana", 9], ["Bia", 7]]
    )
    table = files.read_table(settings, "notas.xlsx")
    assert table["kind"] == "spreadsheet"
    assert table["rows"][0] == ["nome", "nota"]
    assert table["rows"][1] == ["Ana", 9]

    files.write_sheet(
        settings,
        "notas.xlsx",
        [["nome", "nota"], ["Ana", 10]],
        sheet="notas" if "notas" in [s["name"] for s in table["sheets"]] else "Planilha1",
    )
    files.write_sheet(
        settings, "notas.xlsx", [["total", 1]], sheet="Resumo"
    )

    updated = files.read_table(settings, "notas.xlsx")
    names = [sheet["name"] for sheet in updated["sheets"]]
    assert "Resumo" in names
    assert len(names) >= 2
    first = files.read_table(settings, "notas.xlsx", sheet=updated["sheet"])
    assert first["rows"][1][1] in (10, "10")


def test_csv_table_view_and_save(settings):
    files.write_table(settings, "gastos.csv", [["item", "valor"], ["café", 5]])
    table = files.read_table(settings, "gastos.csv")
    assert table["sheet"] == "CSV"
    assert table["rows"][0] == ["item", "valor"]

    files.write_sheet(settings, "gastos.csv", [["item", "valor"], ["pão", 7]])
    text = files.read_file(settings, "gastos.csv").text
    assert "pão" in text and "café" not in text


def test_rename_move_delete_and_restore(settings):
    files.write_file(settings, "velho.txt", "conteúdo")
    renamed = files.rename_entry(settings, "velho.txt", "novo.txt")
    assert renamed["ok"]
    assert "novo.txt" in renamed["path"]

    files.new_folder(settings, "docs")
    moved = files.move_entry(settings, "novo.txt", "docs")
    assert "docs/novo.txt" in moved["path"]

    removed = files.delete_entry(settings, "docs/novo.txt")
    assert removed["ok"]
    trash = files.list_trash(settings)
    assert any(entry["name"] == "novo.txt" for entry in trash["entries"])
    assert not (Path(settings.files.roots[0]) / "docs" / "novo.txt").exists()

    restored = files.restore_entry(settings, removed["trash"], "docs")
    assert restored["ok"]
    assert (Path(settings.files.roots[0]) / "docs" / "novo.txt").read_text(
        encoding="utf-8"
    ) == "conteúdo"


def test_rename_cannot_escape_or_overwrite(settings):
    files.write_file(settings, "a.txt", "a")
    files.write_file(settings, "b.txt", "b")
    with pytest.raises(files.FileError):
        files.rename_entry(settings, "a.txt", "../fora.txt")
    with pytest.raises(files.FileError):
        files.rename_entry(settings, "a.txt", "b.txt")


def test_waveform_peaks(settings):
    path = Path(settings.files.roots[0]) / "onda.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        frames = b"".join(
            struct.pack("<h", 12000 if index % 80 < 40 else -12000)
            for index in range(8000)
        )
        wav.writeframes(frames)
    data = files.audio_waveform(settings, "onda.wav", buckets=100)
    assert data["available"] is True
    assert len(data["peaks"]) == 100
    assert max(data["peaks"]) == 1.0
    assert data["duration"] == pytest.approx(1.0, abs=0.01)


def test_recent_entries(settings):
    files.write_file(settings, "novidade.txt", "oi")
    recent = files.recent_entries(settings, ".", since=0)
    assert any(entry["name"] == "novidade.txt" for entry in recent["entries"])
    future = files.recent_entries(settings, ".", since=9_999_999_999)
    assert future["count"] == 0


def test_ocr_reads_scanned_pdf(settings):
    if not files.ocr_available():
        pytest.skip("rapidocr/pypdfium2 não instalados")
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (900, 260), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=64)
    draw.text((40, 60), "MIKO TESTE 123", fill="black", font=font)
    pdf_path = Path(settings.files.roots[0]) / "escaneado.pdf"
    image.save(pdf_path, "PDF", resolution=150)

    result = files.read_file(settings, "escaneado.pdf")
    assert result.kind == "pdf"
    assert result.meta.get("ocr") is True
    assert "MIKO" in result.text.upper()


def test_ocr_disabled_skips_scan(settings):
    from PIL import Image

    pdf_path = Path(settings.files.roots[0]) / "vazio_scan.pdf"
    Image.new("RGB", (300, 120), "white").save(pdf_path, "PDF")
    settings.files.ocr = False
    result = files.read_file(settings, "vazio_scan.pdf")
    assert result.kind == "pdf"
    assert "nenhum texto" in result.text.lower()
    assert result.meta.get("ocr") is not True
