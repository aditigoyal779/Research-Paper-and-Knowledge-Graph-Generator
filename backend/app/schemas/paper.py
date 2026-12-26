from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

class PaperRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    filename: str
    sha256: str
    page_count: int
    status: str
    created_at: datetime
    is_read: bool = False
    is_saved: bool = False
    feedback: str | None = None
    folder_ids: list[int] = Field(default_factory=list)

class PaperDetail(PaperRead):
    extracted_text: str
