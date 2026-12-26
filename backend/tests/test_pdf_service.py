import asyncio
from io import BytesIO

import pytest
from fastapi import HTTPException
from fastapi import UploadFile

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
