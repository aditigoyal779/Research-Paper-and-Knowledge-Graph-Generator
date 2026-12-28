from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


SourceName = Literal["openalex", "arxiv"]


class SourceSearchResult(BaseModel):
    source: SourceName
    source_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: str | None = None
    publication_year: int | None = None
    publication_date: date | None = None
    publication_type: str | None = None
    doi: str | None = None
    cited_by_count: int = 0
    topics: list[str] = Field(default_factory=list)
    landing_url: str | None = None
    pdf_url: str | None = None
    referenced_works: list[str] = Field(default_factory=list)


class SourceSearchResponse(BaseModel):
    source: SourceName
    query: str
    results: list[SourceSearchResult]


class PaperRecommendation(SourceSearchResult):
    relevance_score: float
    why: str


class RecommendationResponse(BaseModel):
    days: int
    theme: str | None
    results: list[PaperRecommendation]


class WeeklyDigestRead(BaseModel):
    week_start: date
    generated_at: datetime
    theme: str | None
    results: list[PaperRecommendation]
    email_status: Literal[
        "pending",
        "sent",
        "not_configured",
        "failed",
        "no_recipients",
    ]


class SourceImportRequest(BaseModel):
    source: SourceName
    source_id: str = Field(min_length=1, max_length=100)
