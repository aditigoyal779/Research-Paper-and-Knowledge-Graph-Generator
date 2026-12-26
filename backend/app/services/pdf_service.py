import hashlib
from pathlib import Path
import pymupdf
from fastapi import HTTPException, UploadFile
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

async def store_and_extract_pdf(upload: UploadFile) -> dict:
    filename = Path(upload.filename or "paper.pdf").name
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
    destination = settings.upload_path / f"{digest}.pdf"
    if not destination.exists():
        destination.write_bytes(content)

    try:
        document = pymupdf.open(stream=content, filetype="pdf")
        page_text = [_extract_page_text(page) for page in document]
        page_count = len(document)
        metadata = document.metadata or {}
        title = (metadata.get("title") or "").strip()
        text = "\n\n".join(
            f"[PAGE {index + 1}]\n{page.strip()}"
            for index, page in enumerate(page_text) if page.strip()
        )
        document.close()
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="PDF could not be parsed.") from exc

    if not text.strip():
        raise HTTPException(status_code=422, detail="No extractable text found. Scanned PDFs need OCR support.")

    if not title or title.lower() in {"untitled", "untitled document"}:
        title = next((line.strip() for line in text.splitlines() if len(line.strip()) > 12), filename)

    return {
        "title": title[:500],
        "filename": filename[:255],
        "sha256": digest,
        "storage_path": str(destination),
        "page_count": page_count,
        "extracted_text": text,
    }
