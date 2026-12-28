import asyncio
from io import BytesIO

import pymupdf
import pytest
from fastapi import HTTPException, UploadFile

from app.core.config import settings
from app.services.pdf_service import store_and_extract_pdf


def test_upload_limit_is_enforced_while_reading(monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    upload = UploadFile(
        filename="large.pdf",
        file=BytesIO(b"%PDF-" + b"x" * (1024 * 1024)),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(store_and_extract_pdf(upload))

    assert error.value.status_code == 413


def _pdf_bytes(*pages: str) -> bytes:
    document = pymupdf.open()
    for page_text in pages:
        page = document.new_page()
        if page_text:
            page.insert_text((72, 72), page_text)
    document.set_metadata({"title": "PDF Service Test"})
    content = document.tobytes()
    document.close()
    return content


def _scanned_pdf_bytes(*pages: str) -> bytes:
    source = pymupdf.open()
    scanned = pymupdf.open()
    for page_text in pages:
        source_page = source.new_page()
        source_page.insert_text((48, 100), page_text, fontsize=24)
        image = source_page.get_pixmap(
            matrix=pymupdf.Matrix(2, 2),
            alpha=False,
        ).tobytes("png")
        scanned_page = scanned.new_page()
        scanned_page.insert_image(scanned_page.rect, stream=image)
    content = scanned.tobytes()
    source.close()
    scanned.close()
    return content


def test_valid_pdf_is_extracted_and_stored_atomically(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    content = _pdf_bytes("A useful research paper title.", "Evidence on page two.")
    upload = UploadFile(filename="folder\\research.pdf", file=BytesIO(content))

    result = asyncio.run(store_and_extract_pdf(upload))

    assert result["filename"] == "research.pdf"
    assert result["title"] == "PDF Service Test"
    assert result["page_count"] == 2
    assert "[PAGE 1]" in result["extracted_text"]
    assert "[PAGE 2]" in result["extracted_text"]
    assert (tmp_path / "uploads" / f"{result['sha256']}.pdf").read_bytes() == content
    assert list((tmp_path / "uploads").glob("*.tmp")) == []


def test_scanned_pdf_uses_ocr_before_storing(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    content = _scanned_pdf_bytes("Scanned research paper evidence sample.")
    upload = UploadFile(filename="scan.pdf", file=BytesIO(content))

    result = asyncio.run(store_and_extract_pdf(upload))

    assert "Scanned research paper evidence sample." in result["extracted_text"]
    assert result["page_count"] == 1


def test_scanned_pdf_respects_ocr_page_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "MAX_OCR_PAGES", 1)
    content = _scanned_pdf_bytes("First scanned page.", "Second scanned page.")
    upload = UploadFile(filename="scan.pdf", file=BytesIO(content))

    with pytest.raises(HTTPException) as error:
        asyncio.run(store_and_extract_pdf(upload))

    assert error.value.status_code == 413
    assert not (tmp_path / "uploads").exists()


def test_scanned_pdf_requires_ocr_to_be_enabled(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "PDF_OCR_ENABLED", False)
    upload = UploadFile(
        filename="scan.pdf",
        file=BytesIO(_scanned_pdf_bytes("Scanned research paper.")),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(store_and_extract_pdf(upload))

    assert error.value.status_code == 422
    assert "enable PDF_OCR_ENABLED" in error.value.detail


def test_unavailable_ocr_engine_returns_service_error_without_storing(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))

    def unavailable_ocr(self, **kwargs):
        raise RuntimeError("Tesseract is unavailable.")

    monkeypatch.setattr(pymupdf.Page, "get_textpage_ocr", unavailable_ocr)
    upload = UploadFile(
        filename="scan.pdf",
        file=BytesIO(_scanned_pdf_bytes("Scanned research paper.")),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(store_and_extract_pdf(upload))

    assert error.value.status_code == 503
    assert not (tmp_path / "uploads").exists()


@pytest.mark.parametrize(
    ("content", "page_limit", "text_limit", "expected_status"),
    [
        (b"%PDF-not-a-real-document", 1000, 5_000_000, 422),
        (_pdf_bytes(""), 1000, 5_000_000, 422),
        (_pdf_bytes("Page one", "Page two"), 1, 5_000_000, 413),
        (_pdf_bytes("Text longer than limit"), 1000, 10, 413),
    ],
)
def test_rejected_pdf_leaves_no_file_on_disk(
    tmp_path,
    monkeypatch,
    content,
    page_limit,
    text_limit,
    expected_status,
):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "MAX_PDF_PAGES", page_limit)
    monkeypatch.setattr(settings, "MAX_EXTRACTED_TEXT_CHARS", text_limit)
    upload = UploadFile(filename="paper.pdf", file=BytesIO(content))

    with pytest.raises(HTTPException) as error:
        asyncio.run(store_and_extract_pdf(upload))

    assert error.value.status_code == expected_status
    assert not (tmp_path / "uploads").exists()
