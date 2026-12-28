from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=2000)
    top_k: int = Field(default=10, ge=1, le=50)
    paper_ids: list[int] | None = None


class IndexResponse(BaseModel):
    paper_id: int
    chunk_count: int
    embedding_model: str
    embedding_dimensions: int
    already_indexed: bool


class SearchCitation(BaseModel):
    paper_id: int
    paper_title: str
    page: int
    chunk_id: str
    quote: str


class AnswerReference(SearchCitation):
    number: int
    doi: str | None = None
    publication_year: int | None = None
    source: str
    landing_url: str | None = None


class SearchResult(BaseModel):
    chunk_id: str
    paper_id: int
    paper_title: str
    page: int
    text: str
    score: float
    keyword_score: float
    semantic_score: float
    graph_score: float
    rankings: dict[str, int]
    citation: SearchCitation


class SearchResponse(BaseModel):
    query: str
    top_k: int
    retrieval_methods: list[str]
    results: list[SearchResult]
    graph_matches: list[dict]


class AnswerResponse(BaseModel):
    query: str
    subqueries: list[str]
    answer_method: str
    answer: str
    citations: list[SearchCitation]
    references: list[AnswerReference]
    evidence: list[SearchResult]
