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


class AnalyticsOverview(BaseModel):
    total_papers: int
    indexed_papers: int
    graph_analyzed_papers: int
    upload_trend: list[UploadTrend]
    topics: list[TopicTrend]


class PaperComparison(BaseModel):
    paper_id: int
    title: str
    methodology: dict
    research_objectives: list[dict]
    research_findings: list[dict]
    research_gaps: list[dict]
    limitations_and_future_work: list[dict]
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
