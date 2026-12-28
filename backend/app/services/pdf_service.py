import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import pymupdf
from fastapi import HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.config import settings

PDF_MAGIC = b"%PDF-"

def _extract_page_text(page) -> str:
    """Extract text blocks in a more reliable reading order."""

    page_width = page.rect.width
    blocks = []

    for block in page.get_text("blocks"):
        x0, y0, x1, y1, block_text = block[:5]
        block_type = block[6] if len(block) > 6 else 0

        # Ignore images and empty blocks.
        if block_type != 0 or not block_text.strip():
            continue

        blocks.append({
            "x0": x0,
            "y0": y0,
            "x1": x1,
            "y1": y1,
            "text": block_text.strip(),
        })

    if not blocks:
        return ""

    # Identify blocks that span most of the page width.
    full_width_blocks = [
        block for block in blocks
        if (block["x1"] - block["x0"]) >= page_width * 0.68
    ]

    column_blocks = [
        block for block in blocks
        if block not in full_width_blocks
    ]

    # If the page has no clear two-column structure,
    # retain ordinary top-to-bottom reading order.
    has_left = any(
        (block["x0"] + block["x1"]) / 2 < page_width / 2
        for block in column_blocks
    )
    has_right = any(
        (block["x0"] + block["x1"]) / 2 >= page_width / 2
        for block in column_blocks
    )

    if not (has_left and has_right):
        return "\n".join(
            block["text"]
            for block in sorted(blocks, key=lambda b: (b["y0"], b["x0"]))
        )

    # Full-width blocks act as separators between column regions.
    separators = sorted(full_width_blocks, key=lambda b: b["y0"])

    result = []
    remaining = sorted(column_blocks, key=lambda b: b["y0"])
    previous_y = 0

    for separator in separators:
        separator_y = separator["y0"]

        band = [
            block for block in remaining
            if previous_y <= block["y0"] < separator_y
        ]

        left_column = [
            block for block in band
            if (block["x0"] + block["x1"]) / 2 < page_width / 2
        ]

        right_column = [
            block for block in band
            if (block["x0"] + block["x1"]) / 2 >= page_width / 2
        ]

        for column in (left_column, right_column):
            result.extend(
                block["text"]
                for block in sorted(column, key=lambda b: b["y0"])
            )

        result.append(separator["text"])
        previous_y = separator["y1"]

    # Process the final column region below the last separator.
    band = [
        block for block in remaining
        if block["y0"] >= previous_y
    ]

    left_column = [
        block for block in band
        if (block["x0"] + block["x1"]) / 2 < page_width / 2
    ]

    right_column = [
        block for block in band
        if (block["x0"] + block["x1"]) / 2 >= page_width / 2
    ]

    for column in (left_column, right_column):
        result.extend(
            block["text"]
            for block in sorted(column, key=lambda b: b["y0"])
        )

    return "\n".join(result)


def _extract_ocr_page_text(page: pymupdf.Page) -> str:
    try:
        text_page = page.get_textpage_ocr(
            language=settings.PDF_OCR_LANGUAGE,
            dpi=settings.PDF_OCR_DPI,
            full=True,
            tessdata=settings.TESSDATA_PATH or None,
        )
        return page.get_text("text", textpage=text_page).strip()
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="PDF OCR is unavailable. Install Tesseract and its language data.",
        ) from exc


async def store_and_extract_pdf(upload: UploadFile) -> dict:
    filename = Path((upload.filename or "paper.pdf").replace("\\", "/")).name
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Only PDF files are accepted.")

    maximum_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    content_buffer = bytearray()
    while True:
        chunk = await upload.read(min(64 * 1024, maximum_bytes - len(content_buffer) + 1))
        if not chunk:
            break
        if len(content_buffer) + len(chunk) > maximum_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds {settings.MAX_UPLOAD_MB} MB limit.",
            )
        content_buffer.extend(chunk)
    content = bytes(content_buffer)
    if not content.startswith(PDF_MAGIC):
        raise HTTPException(status_code=415, detail="The uploaded file is not a valid PDF.")

    digest = hashlib.sha256(content).hexdigest()
    return await run_in_threadpool(
        _extract_and_store_pdf,
        filename[:255],
        content,
        digest,
    )


def _extract_and_store_pdf(filename: str, content: bytes, digest: str) -> dict:
    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass:
                raise HTTPException(
                    status_code=422,
                    detail="Password-protected PDFs are not supported.",
                )
            page_count = document.page_count
            if page_count > settings.MAX_PDF_PAGES:
                raise HTTPException(
                    status_code=413,
                    detail=f"PDF exceeds the {settings.MAX_PDF_PAGES}-page limit.",
                )

            page_text = []
            extracted_characters = 0
            ocr_page_count = 0
            for page in document:
                extracted = _extract_page_text(page)
                if not extracted and page.get_images(full=True):
                    if not settings.PDF_OCR_ENABLED:
                        raise HTTPException(
                            status_code=422,
                            detail="Scanned PDF pages require OCR; enable PDF_OCR_ENABLED.",
                        )
                    if ocr_page_count >= settings.MAX_OCR_PAGES:
                        raise HTTPException(
                            status_code=413,
                            detail=f"PDF exceeds the {settings.MAX_OCR_PAGES}-page OCR limit.",
                        )
                    ocr_page_count += 1
                    extracted = _extract_ocr_page_text(page)
                extracted_characters += len(extracted)
                if extracted_characters > settings.MAX_EXTRACTED_TEXT_CHARS:
                    raise HTTPException(
                        status_code=413,
                        detail=(
                            "PDF text exceeds the "
                            f"{settings.MAX_EXTRACTED_TEXT_CHARS}-character limit."
                        ),
                    )
                page_text.append(extracted)
            metadata = document.metadata or {}
            metadata_title = metadata.get("title")
            title = metadata_title.strip() if isinstance(metadata_title, str) else ""

        text = "\n\n".join(
            f"[PAGE {index + 1}]\n{page.strip()}"
            for index, page in enumerate(page_text) if page.strip()
        )
    except HTTPException:
        raise
    except (pymupdf.FileDataError, pymupdf.EmptyFileError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="PDF could not be parsed.") from exc

    if not text.strip():
        raise HTTPException(status_code=422, detail="No extractable text found. Scanned PDFs need OCR support.")
    if len(text) > settings.MAX_EXTRACTED_TEXT_CHARS:
        raise HTTPException(
            status_code=413,
            detail=(
                "PDF text exceeds the "
                f"{settings.MAX_EXTRACTED_TEXT_CHARS}-character limit."
            ),
        )

    if not title or title.lower() in {"untitled", "untitled document"}:
        title = next((line.strip() for line in text.splitlines() if len(line.strip()) > 12), filename)

    try:
        destination = settings.upload_path / f"{digest}.pdf"
        temporary_path = None
        try:
            with NamedTemporaryFile(
                mode="wb",
                dir=destination.parent,
                prefix=f".{digest}.",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                temporary_file.write(content)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_path, destination)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="PDF could not be stored.") from exc

    return {
        "title": title[:500],
        "filename": filename,
        "sha256": digest,
        "storage_path": str(destination),
        "page_count": page_count,
        "extracted_text": text,
    }
