from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field

class PaperRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    filename: str | None
    sha256: str | None
    page_count: int
    status: str
    created_at: datetime
    source: str = "upload"
    source_id: str | None = None
    doi: str | None = None
    publication_year: int | None = None
    publication_date: date | None = None
    publication_type: str | None = None
    cited_by_count: int = 0
    authors: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    abstract: str | None = None
    landing_url: str | None = None
    pdf_url: str | None = None
    referenced_works: list[str] = Field(default_factory=list)
    is_read: bool = False
    is_saved: bool = False
    feedback: str | None = None
    folder_ids: list[int] = Field(default_factory=list)

class PaperDetail(PaperRead):
    extracted_text: str
