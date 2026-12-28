from datetime import date

from pydantic import BaseModel, Field


class CompareRequest(BaseModel):
    paper_ids: list[int] = Field(min_length=2, max_length=10)


class UploadTrend(BaseModel):
    date: date
    count: int


class TopicTrend(BaseModel):
    name: str
    category: str
    paper_count: int


class PublicationYearTrend(BaseModel):
    year: int
    paper_count: int


class PublicationTypeTrend(BaseModel):
    publication_type: str
    paper_count: int


class SourceCount(BaseModel):
    source: str
    paper_count: int


class AnalyticsOverview(BaseModel):
    total_papers: int
    indexed_papers: int
    graph_analyzed_papers: int
    upload_trend: list[UploadTrend]
    topics: list[TopicTrend]
    publication_years: list[PublicationYearTrend]
    publication_types: list[PublicationTypeTrend]
    source_counts: list[SourceCount]
    total_citations: int
    available_years: list[int]
    available_publication_types: list[str]
    filters: dict[str, int | str | None]


class PaperComparison(BaseModel):
    paper_id: int
    title: str
    methodology: dict
    research_objectives: list[dict]
    research_problems: list[dict]
    research_findings: list[dict]
    research_gaps: list[dict]
    limitations_and_future_work: list[dict]
    author_contributions: list[dict]
    algorithms_and_methods: list[dict]
    datasets: list[dict]
    evaluation_metrics: list[dict]


class CompareResponse(BaseModel):
    papers: list[PaperComparison]


class GapEvidence(BaseModel):
    paper_id: int
    paper_title: str
    page: int
    text: str


class ResearchGapCandidate(BaseModel):
    statement: str
    supporting_papers: int
    evidence: list[GapEvidence]
    interpretation: str
