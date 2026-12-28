import logging
import math
import re
import time
from threading import Lock
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from urllib.parse import unquote, urlparse

import httpx
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.paper import Paper
from app.models.graph import GraphEvidence, GraphNode
from app.schemas.sources import (
    PaperRecommendation,
    RecommendationResponse,
    SourceName,
    SourceSearchResult,
)

logger = logging.getLogger(__name__)
_arxiv_request_lock = Lock()
_last_arxiv_request = 0.0

OPENALEX_BASE_URL = "https://api.openalex.org"
ARXIV_API_URL = "https://export.arxiv.org/api/query"
ATOM_NAMESPACE = "{http://www.w3.org/2005/Atom}"
ARXIV_NAMESPACE = "{http://arxiv.org/schemas/atom}"


class InvalidSourceRecord(ValueError):
    pass


def _doi(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.strip().lower()
    normalized = re.sub(r"^https?://(dx\.)?doi\.org/", "", normalized)
    return normalized if re.fullmatch(r"10\.\d{4,9}/\S+", normalized) else None


def _https_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    if parsed.scheme == "https" and parsed.hostname:
        return value
    return None


def _openalex_work_id(value: str) -> str:
    work_id = unquote(value.strip()).rstrip("/").rsplit("/", 1)[-1].upper()
    if not re.fullmatch(r"W\d{1,20}", work_id):
        raise InvalidSourceRecord("The OpenAlex work ID is invalid.")
    return work_id


def _arxiv_id(value: str) -> str:
    identifier = unquote(value.strip()).rstrip("/").rsplit("/abs/", 1)[-1]
    identifier = re.sub(r"^https?://arxiv\.org/", "", identifier, flags=re.IGNORECASE)
    match = re.fullmatch(r"((?:\d{4}\.\d{4,5})|(?:[a-z][a-z.-]+/\d{7}))(?:v\d+)?", identifier, re.IGNORECASE)
    if match is None:
        raise InvalidSourceRecord("The arXiv identifier is invalid.")
    return match.group(1).lower()


def _request_json(url: str, params: dict[str, str | int]) -> dict:
    try:
        response = httpx.get(url, params=params, timeout=15.0)
        response.raise_for_status()
        payload = response.json()
    except httpx.TimeoutException as exc:
        logger.warning("Scholarly source request timed out: %s", url)
        raise HTTPException(status_code=504, detail="The paper source timed out.") from exc
    except httpx.HTTPStatusError as exc:
        logger.warning("Scholarly source returned HTTP %s: %s", exc.response.status_code, url)
        if exc.response.status_code == 429:
            raise HTTPException(
                status_code=429,
                detail="The source rate limit was reached. Configure OPENALEX_API_KEY or retry later.",
            ) from exc
        raise HTTPException(status_code=502, detail="The paper source is temporarily unavailable.") from exc
    except httpx.RequestError as exc:
        logger.warning("Scholarly source request failed: %s", url)
        raise HTTPException(status_code=502, detail="The paper source is temporarily unavailable.") from exc
    except ValueError as exc:
        logger.warning("Scholarly source returned invalid JSON: %s", url)
        raise HTTPException(status_code=502, detail="The paper source returned invalid data.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=502, detail="The paper source returned invalid data.")
    return payload


def _request_xml(url: str, params: dict[str, str | int]) -> ET.Element:
    global _last_arxiv_request
    with _arxiv_request_lock:
        wait = 3.0 - (time.monotonic() - _last_arxiv_request)
        if wait > 0:
            time.sleep(wait)
        _last_arxiv_request = time.monotonic()
    try:
        response = httpx.get(url, params=params, timeout=20.0)
        response.raise_for_status()
        return ET.fromstring(response.text)
    except httpx.TimeoutException as exc:
        logger.warning("Scholarly source request timed out: %s", url)
        raise HTTPException(status_code=504, detail="The paper source timed out.") from exc
    except httpx.HTTPStatusError as exc:
        logger.warning("Scholarly source returned HTTP %s: %s", exc.response.status_code, url)
        if exc.response.status_code == 429:
            raise HTTPException(
                status_code=429,
                detail="The arXiv rate limit was reached. Please wait before trying again.",
            ) from exc
        raise HTTPException(status_code=502, detail="The paper source is temporarily unavailable.") from exc
    except httpx.RequestError as exc:
        logger.warning("Scholarly source request failed: %s", url)
        raise HTTPException(status_code=502, detail="The paper source is temporarily unavailable.") from exc
    except ET.ParseError as exc:
        logger.warning("Scholarly source returned invalid Atom XML: %s", url)
        raise HTTPException(status_code=502, detail="The paper source returned invalid data.") from exc


def _openalex_params(**params: str | int) -> dict[str, str | int]:
    result = dict(params)
    if settings.OPENALEX_API_KEY.strip():
        result["api_key"] = settings.OPENALEX_API_KEY.strip()
    if settings.OPENALEX_MAILTO.strip():
        result["mailto"] = settings.OPENALEX_MAILTO.strip()
    return result


def _abstract_from_inverted_index(inverted_index: object) -> str | None:
    if not isinstance(inverted_index, dict):
        return None
    positions: dict[int, str] = {}
    for word, indexes in inverted_index.items():
        if isinstance(word, str) and isinstance(indexes, list):
            for index in indexes:
                if isinstance(index, int) and index >= 0:
                    positions[index] = word
    if not positions:
        return None
    return " ".join(positions[index] for index in sorted(positions))


def _from_openalex(work: dict) -> SourceSearchResult:
    work_id = _openalex_work_id(str(work.get("id", "")))
    authorships = work.get("authorships")
    if not isinstance(authorships, list):
        authorships = []
    authors = [
        author["author"]["display_name"]
        for author in authorships
        if isinstance(author, dict)
        and isinstance(author.get("author"), dict)
        and isinstance(author["author"].get("display_name"), str)
    ][:100]
    source_topics = work.get("topics")
    if not isinstance(source_topics, list):
        source_topics = []
    topics = [
        topic["display_name"]
        for topic in source_topics
        if isinstance(topic, dict) and isinstance(topic.get("display_name"), str)
    ][:25]
    primary_location = work.get("primary_location") or {}
    if not isinstance(primary_location, dict):
        primary_location = {}
    publication_date = work.get("publication_date")
    try:
        published = date.fromisoformat(publication_date) if isinstance(publication_date, str) else None
    except ValueError:
        published = None
    title = work.get("title")
    if not isinstance(title, str) or not title.strip():
        raise HTTPException(status_code=502, detail="OpenAlex returned a paper without a title.")
    raw_year = work.get("publication_year")
    year = raw_year if isinstance(raw_year, int) and not isinstance(raw_year, bool) else None
    raw_citation_count = work.get("cited_by_count")
    try:
        citation_count = max(0, int(raw_citation_count or 0))
    except (TypeError, ValueError):
        citation_count = 0
    raw_references = work.get("referenced_works")
    if not isinstance(raw_references, list):
        raw_references = []
    return SourceSearchResult(
        source="openalex",
        source_id=work_id,
        title=title.strip(),
        authors=authors,
        abstract=_abstract_from_inverted_index(work.get("abstract_inverted_index")),
        publication_year=year,
        publication_date=published,
        publication_type=work.get("type") if isinstance(work.get("type"), str) else None,
        doi=_doi(work.get("doi")),
        cited_by_count=citation_count,
        topics=topics,
        landing_url=_https_url(primary_location.get("landing_page_url")) or f"https://openalex.org/{work_id}",
        pdf_url=_https_url(primary_location.get("pdf_url")),
        referenced_works=[
            item for item in raw_references
            if isinstance(item, str)
        ][:2000],
    )


def _arxiv_entry(entry: ET.Element) -> SourceSearchResult:
    entry_id = entry.findtext(f"{ATOM_NAMESPACE}id", default="")
    source_id = _arxiv_id(entry_id)
    title = " ".join((entry.findtext(f"{ATOM_NAMESPACE}title", default="") or "").split())
    if not title:
        raise HTTPException(status_code=502, detail="arXiv returned a paper without a title.")
    published_value = entry.findtext(f"{ATOM_NAMESPACE}published", default="")
    try:
        published = date.fromisoformat(published_value[:10])
    except ValueError:
        published = None
    authors = [
        " ".join((author.findtext(f"{ATOM_NAMESPACE}name", default="") or "").split())
        for author in entry.findall(f"{ATOM_NAMESPACE}author")
    ]
    authors = [author for author in authors if author][:100]
    categories = [
        category.get("term", "")
        for category in entry.findall(f"{ATOM_NAMESPACE}category")
        if category.get("term")
    ][:25]
    links = entry.findall(f"{ATOM_NAMESPACE}link")
    pdf_url = next(
        (
            link.get("href")
            for link in links
            if link.get("title") == "pdf" and link.get("href")
        ),
        f"https://arxiv.org/pdf/{source_id}",
    )
    doi = entry.findtext(f"{ARXIV_NAMESPACE}doi")
    return SourceSearchResult(
        source="arxiv",
        source_id=source_id,
        title=title,
        authors=authors,
        abstract=" ".join((entry.findtext(f"{ATOM_NAMESPACE}summary", default="") or "").split()) or None,
        publication_year=published.year if published else None,
        publication_date=published,
        publication_type="preprint",
        doi=_doi(doi),
        topics=categories,
        landing_url=f"https://arxiv.org/abs/{source_id}",
        pdf_url=_https_url(pdf_url),
    )


def search_papers(source: SourceName, query: str, limit: int) -> list[SourceSearchResult]:
    normalized_query = " ".join(query.split())
    if source == "openalex":
        payload = _request_json(
            f"{OPENALEX_BASE_URL}/works",
            _openalex_params(
                search=normalized_query,
                **{"per-page": limit},
                select=(
                    "id,doi,title,publication_year,publication_date,cited_by_count,"
                    "authorships,abstract_inverted_index,primary_location,topics,"
                    "referenced_works,type"
                ),
            ),
        )
        results = payload.get("results")
        if not isinstance(results, list):
            raise HTTPException(status_code=502, detail="OpenAlex returned invalid data.")
        return [_from_openalex(item) for item in results if isinstance(item, dict)]

    query_atom = " ".join(normalized_query.split())
    root = _request_xml(
        ARXIV_API_URL,
        {
            "search_query": f"all:{query_atom}",
            "start": 0,
            "max_results": limit,
            "sortBy": "relevance",
            "sortOrder": "descending",
        },
    )
    return [
        _arxiv_entry(entry)
        for entry in root.findall(f"{ATOM_NAMESPACE}entry")
    ]


def fetch_paper(source: SourceName, source_id: str) -> SourceSearchResult:
    if source == "openalex":
        work_id = _openalex_work_id(source_id)
        payload = _request_json(
            f"{OPENALEX_BASE_URL}/works/{work_id}",
            _openalex_params(
                select=(
                    "id,doi,title,publication_year,publication_date,cited_by_count,"
                    "authorships,abstract_inverted_index,primary_location,topics,"
                    "referenced_works,type"
                ),
            ),
        )
        return _from_openalex(payload)

    normalized_id = _arxiv_id(source_id)
    root = _request_xml(
        ARXIV_API_URL,
        {"id_list": normalized_id, "start": 0, "max_results": 1},
    )
    entries = root.findall(f"{ATOM_NAMESPACE}entry")
    if not entries:
        raise HTTPException(status_code=404, detail="The paper was not found at arXiv.")
    return _arxiv_entry(entries[0])


def import_paper(db: Session, tenant_id: int, item: SourceSearchResult) -> tuple[Paper, bool]:
    existing = db.scalar(
        select(Paper).where(
            Paper.tenant_id == tenant_id,
            Paper.source == item.source,
            Paper.source_id == item.source_id,
        )
    )
    if existing is None and item.doi:
        existing = db.scalar(
            select(Paper).where(
                Paper.tenant_id == tenant_id,
                func.lower(Paper.doi) == item.doi,
            )
        )
    if existing is not None:
        _apply_metadata(existing, item)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail="This paper is already in the library.") from None
        db.refresh(existing)
        return existing, False

    paper = Paper(
        tenant_id=tenant_id,
        title=item.title,
        filename=None,
        sha256=None,
        storage_path=None,
        page_count=0,
        extracted_text="",
        status="metadata_only",
        source=item.source,
        source_id=item.source_id,
        doi=item.doi,
        publication_year=item.publication_year,
        publication_date=item.publication_date,
        publication_type=item.publication_type,
        cited_by_count=item.cited_by_count,
        authors=item.authors,
        topics=item.topics,
        abstract=item.abstract,
        landing_url=item.landing_url,
        pdf_url=item.pdf_url,
        referenced_works=item.referenced_works,
    )
    db.add(paper)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This paper is already in the library.") from None
    db.refresh(paper)
    return paper, True


def recommend_recent_papers(
    db: Session,
    tenant_id: int,
    days: int,
    limit: int,
) -> RecommendationResponse:
    papers = db.scalars(
        select(Paper)
        .where(Paper.tenant_id == tenant_id)
        .order_by(Paper.created_at.desc())
        .limit(settings.MAX_ANALYTICS_PAPERS)
    ).all()
    topic_counts: dict[str, int] = {}
    for paper in papers:
        for topic in paper.topics or []:
            if isinstance(topic, str) and topic.strip():
                topic_counts[topic.strip()] = topic_counts.get(topic.strip(), 0) + 1
    graph_topics = db.execute(
        select(
            GraphNode.canonical_name,
            func.count(func.distinct(GraphEvidence.paper_id)),
        )
        .join(GraphEvidence, GraphEvidence.node_id == GraphNode.id)
        .join(Paper, Paper.id == GraphEvidence.paper_id)
        .where(
            GraphNode.tenant_id == tenant_id,
            Paper.tenant_id == tenant_id,
            GraphNode.entity_type.in_(("Algorithm", "Dataset", "Metric")),
        )
        .group_by(GraphNode.id, GraphNode.canonical_name)
        .order_by(func.count(func.distinct(GraphEvidence.paper_id)).desc())
        .limit(10)
    ).all()
    for name, count in graph_topics:
        topic_counts.setdefault(name, count)

    interests = [
        topic
        for topic, _ in sorted(
            topic_counts.items(),
            key=lambda item: (-item[1], item[0].casefold()),
        )[:5]
    ]
    if not interests:
        return RecommendationResponse(days=days, theme=None, results=[])

    theme = " ".join(interests[:3])
    published_after = (date.today() - timedelta(days=days)).isoformat()
    payload = _request_json(
        f"{OPENALEX_BASE_URL}/works",
        _openalex_params(
            search=theme,
            filter=f"from_publication_date:{published_after}",
            sort="publication_date:desc",
            **{"per-page": 50},
            select=(
                "id,doi,title,publication_year,publication_date,cited_by_count,"
                "authorships,abstract_inverted_index,primary_location,topics,"
                "referenced_works,type"
            ),
        ),
    )
    work_rows = payload.get("results")
    if not isinstance(work_rows, list):
        raise HTTPException(status_code=502, detail="OpenAlex returned invalid data.")
    imported_ids = {
        paper.source_id.upper()
        for paper in papers
        if paper.source == "openalex" and paper.source_id
    }
    imported_dois = {
        normalized for paper in papers if (normalized := _doi(paper.doi))
    }
    recommendations = []
    for row in work_rows:
        if not isinstance(row, dict):
            continue
        item = _from_openalex(row)
        if item.source_id.upper() in imported_ids or (item.doi and item.doi in imported_dois):
            continue
        searchable_text = " ".join(
            [item.title, item.abstract or "", *item.topics]
        ).casefold()
        matches = [interest for interest in interests if interest.casefold() in searchable_text]
        match_count = len(matches)
        recency_score = 0.0
        if item.publication_date:
            age_days = max(0, (date.today() - item.publication_date).days)
            recency_score = max(0.0, 1.0 - age_days / days)
        citation_score = min(1.0, math.log1p(item.cited_by_count) / 10)
        relevance_score = round(
            (match_count / len(interests)) * 0.7 + recency_score * 0.2 + citation_score * 0.1,
            4,
        )
        rationale_topics = matches[:3] or interests[:2]
        why = (
            "Matches your library's research themes: "
            + ", ".join(rationale_topics)
            + "."
        )
        recommendations.append(PaperRecommendation(
            **item.model_dump(),
            relevance_score=relevance_score,
            why=why,
        ))
    recommendations.sort(
        key=lambda item: (
            -item.relevance_score,
            -(item.publication_date.toordinal() if item.publication_date else 0),
            -item.cited_by_count,
        )
    )
    return RecommendationResponse(
        days=days,
        theme=theme,
        results=recommendations[:limit],
    )


def _apply_metadata(paper: Paper, item: SourceSearchResult) -> None:
    if paper.status != "metadata_only":
        paper.source_id = item.source_id
    elif paper.source != "openalex" or item.source == "openalex":
        paper.source = item.source
        paper.source_id = item.source_id
    paper.doi = item.doi or paper.doi
    paper.publication_year = item.publication_year or paper.publication_year
    paper.publication_date = item.publication_date or paper.publication_date
    paper.publication_type = item.publication_type or paper.publication_type
    paper.cited_by_count = item.cited_by_count
    paper.authors = item.authors or paper.authors
    paper.topics = item.topics or paper.topics
    paper.abstract = item.abstract or paper.abstract
    paper.landing_url = item.landing_url or paper.landing_url
    paper.pdf_url = item.pdf_url or paper.pdf_url
    paper.referenced_works = item.referenced_works or paper.referenced_works
    if paper.status == "metadata_only":
        paper.title = item.title
