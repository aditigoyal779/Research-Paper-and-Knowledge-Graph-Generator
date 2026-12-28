from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.api.dependencies import Principal, get_current_principal
from app.core.config import settings
from app.db.session import get_db
from app.models.graph import GraphEvidence, GraphNode
from app.models.paper import Paper
from app.models.retrieval import PaperIndexState
from app.schemas.analytics import (
    AnalyticsOverview,
    CompareRequest,
    CompareResponse,
    ResearchGapCandidate,
)
from app.services.graph_service import normalize_name
from app.services.scientific_analysis import analyze_paper

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _tenant_papers(db: Session, tenant_id: int) -> list[Paper]:
    return db.scalars(
        select(Paper)
        .where(Paper.tenant_id == tenant_id)
        .order_by(Paper.created_at.desc(), Paper.id.desc())
        .limit(settings.MAX_ANALYTICS_PAPERS)
    ).all()


@router.get("/overview", response_model=AnalyticsOverview)
def analytics_overview(
    days: int = 30,
    year_from: int | None = None,
    year_to: int | None = None,
    publication_type: str | None = None,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    if not 1 <= days <= 365:
        raise HTTPException(status_code=422, detail="days must be between 1 and 365.")
    if year_from is not None and not 1500 <= year_from <= 2200:
        raise HTTPException(status_code=422, detail="year_from must be between 1500 and 2200.")
    if year_to is not None and not 1500 <= year_to <= 2200:
        raise HTTPException(status_code=422, detail="year_to must be between 1500 and 2200.")
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(status_code=422, detail="year_from cannot exceed year_to.")
    if publication_type is not None:
        publication_type = publication_type.strip()
        if not publication_type or len(publication_type) > 100:
            raise HTTPException(status_code=422, detail="publication_type is invalid.")

    filters = [Paper.tenant_id == principal.tenant_id]
    if year_from is not None:
        filters.append(Paper.publication_year >= year_from)
    if year_to is not None:
        filters.append(Paper.publication_year <= year_to)
    if publication_type is not None:
        filters.append(Paper.publication_type == publication_type)

    total_papers = db.scalar(
        select(func.count(Paper.id)).where(*filters)
    ) or 0
    indexed_papers = db.scalar(
        select(func.count(PaperIndexState.paper_id))
        .join(Paper, Paper.id == PaperIndexState.paper_id)
        .where(*filters)
    ) or 0
    graph_analyzed_papers = db.scalar(
        select(func.count(distinct(GraphEvidence.paper_id)))
        .join(Paper, Paper.id == GraphEvidence.paper_id)
        .where(*filters)
    ) or 0

    start_date = datetime.now(timezone.utc).date() - timedelta(days=days - 1)
    grouped_uploads = db.execute(
        select(func.date(Paper.created_at), func.count(Paper.id))
        .where(
            *filters,
            Paper.created_at >= datetime.combine(
                start_date,
                datetime.min.time(),
                tzinfo=timezone.utc,
            ),
        )
        .group_by(func.date(Paper.created_at))
    ).all()
    counts_by_date = {str(day): count for day, count in grouped_uploads}
    upload_trend = [
        {"date": start_date + timedelta(days=offset), "count": counts_by_date.get(
            str(start_date + timedelta(days=offset)), 0
        )}
        for offset in range(days)
    ]

    topics = db.execute(
        select(
            GraphNode.canonical_name,
            GraphNode.entity_type,
            func.count(distinct(GraphEvidence.paper_id)),
        )
        .join(GraphEvidence, GraphEvidence.node_id == GraphNode.id)
        .join(Paper, Paper.id == GraphEvidence.paper_id)
        .where(
            GraphNode.tenant_id == principal.tenant_id,
            *filters,
            GraphNode.entity_type.in_(("Algorithm", "Dataset", "Metric")),
        )
        .group_by(GraphNode.id, GraphNode.canonical_name, GraphNode.entity_type)
        .order_by(func.count(distinct(GraphEvidence.paper_id)).desc(), GraphNode.canonical_name)
        .limit(25)
    ).all()

    publication_years = db.execute(
        select(Paper.publication_year, func.count(Paper.id))
        .where(*filters, Paper.publication_year.is_not(None))
        .group_by(Paper.publication_year)
        .order_by(Paper.publication_year)
    ).all()
    publication_types = db.execute(
        select(Paper.publication_type, func.count(Paper.id))
        .where(*filters, Paper.publication_type.is_not(None))
        .group_by(Paper.publication_type)
        .order_by(func.count(Paper.id).desc(), Paper.publication_type)
    ).all()
    source_counts = db.execute(
        select(Paper.source, func.count(Paper.id))
        .where(*filters)
        .group_by(Paper.source)
        .order_by(func.count(Paper.id).desc(), Paper.source)
    ).all()
    available_years = db.scalars(
        select(Paper.publication_year)
        .where(Paper.tenant_id == principal.tenant_id, Paper.publication_year.is_not(None))
        .distinct()
        .order_by(Paper.publication_year.desc())
    ).all()
    available_publication_types = db.scalars(
        select(Paper.publication_type)
        .where(Paper.tenant_id == principal.tenant_id, Paper.publication_type.is_not(None))
        .distinct()
        .order_by(Paper.publication_type)
    ).all()
    metadata_topic_counts: dict[str, int] = {}
    metadata_papers = db.scalars(
        select(Paper)
        .where(*filters)
        .order_by(Paper.created_at.desc())
        .limit(settings.MAX_ANALYTICS_PAPERS)
    ).all()
    for paper in metadata_papers:
        for topic in paper.topics or []:
            if isinstance(topic, str) and topic.strip():
                metadata_topic_counts[topic] = metadata_topic_counts.get(topic, 0) + 1
    combined_topics = [
        {"name": name, "category": category, "paper_count": count}
        for name, category, count in topics
    ]
    known_topics = {item["name"].casefold() for item in combined_topics}
    combined_topics.extend(
        {"name": name, "category": "Topic", "paper_count": count}
        for name, count in sorted(
            metadata_topic_counts.items(),
            key=lambda item: (-item[1], item[0].casefold()),
        )
        if name.casefold() not in known_topics
    )
    return {
        "total_papers": total_papers,
        "indexed_papers": indexed_papers,
        "graph_analyzed_papers": graph_analyzed_papers,
        "upload_trend": upload_trend,
        "topics": combined_topics[:50],
        "publication_years": [
            {"year": year, "paper_count": count}
            for year, count in publication_years
        ],
        "publication_types": [
            {"publication_type": kind, "paper_count": count}
            for kind, count in publication_types
        ],
        "source_counts": [
            {"source": source, "paper_count": count}
            for source, count in source_counts
        ],
        "total_citations": db.scalar(
            select(func.coalesce(func.sum(Paper.cited_by_count), 0)).where(*filters)
        ) or 0,
        "available_years": list(available_years),
        "available_publication_types": list(available_publication_types),
        "filters": {
            "year_from": year_from,
            "year_to": year_to,
            "publication_type": publication_type,
        },
    }


@router.post("/compare", response_model=CompareResponse)
def compare_papers(
    request: CompareRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    if len(set(request.paper_ids)) != len(request.paper_ids):
        raise HTTPException(status_code=422, detail="paper_ids must not contain duplicates.")
    papers = db.scalars(
        select(Paper).where(
            Paper.id.in_(request.paper_ids),
            Paper.tenant_id == principal.tenant_id,
        )
    ).all()
    papers_by_id = {paper.id: paper for paper in papers}
    missing = [paper_id for paper_id in request.paper_ids if paper_id not in papers_by_id]
    if missing:
        raise HTTPException(status_code=404, detail="One or more papers were not found.")

    comparisons = []
    for paper_id in request.paper_ids:
        paper = papers_by_id[paper_id]
        if not paper.extracted_text:
            raise HTTPException(
                status_code=422,
                detail=f"Paper {paper_id} has no extracted text to compare.",
            )
        analysis = analyze_paper(paper.extracted_text)
        comparisons.append({
            "paper_id": paper.id,
            "title": paper.title,
            "methodology": analysis["methodology"],
            "research_objectives": analysis["research_objectives"],
            "research_problems": analysis["research_problems"],
            "research_findings": analysis["research_findings"],
            "research_gaps": analysis["research_gaps"],
            "limitations_and_future_work": analysis["limitations_and_future_work"],
            "author_contributions": analysis["author_contributions"],
            "algorithms_and_methods": analysis["algorithms_and_methods"],
            "datasets": analysis["datasets"],
            "evaluation_metrics": analysis["evaluation_metrics"],
        })
    return {"papers": comparisons}


@router.get("/research-gaps", response_model=list[ResearchGapCandidate])
def recurring_research_gaps(
    min_papers: int = 2,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    if not 2 <= min_papers <= 10:
        raise HTTPException(status_code=422, detail="min_papers must be between 2 and 10.")

    papers = _tenant_papers(db, principal.tenant_id)
    grouped = defaultdict(dict)
    statements = {}
    for paper in papers:
        if not paper.extracted_text:
            continue
        for item in analyze_paper(paper.extracted_text)["research_gaps"]:
            statement = " ".join(item["text"].split())
            key = normalize_name(statement)
            if not key or not isinstance(item.get("page"), int):
                continue
            statements.setdefault(key, statement)
            grouped[key].setdefault(
                paper.id,
                {
                    "paper_id": paper.id,
                    "paper_title": paper.title,
                    "page": item["page"],
                    "text": statement,
                },
            )

    candidates = [
        {
            "statement": statements[key],
            "supporting_papers": len(evidence),
            "evidence": list(evidence.values()),
            "interpretation": (
                "Heuristic recurrence based on normalized extracted statements; "
                "this is a candidate pattern, not proof of a research gap. "
                f"Computed from the most recent {settings.MAX_ANALYTICS_PAPERS} papers at most."
            ),
        }
        for key, evidence in grouped.items()
        if len(evidence) >= min_papers
    ]
    return sorted(
        candidates,
        key=lambda item: (-item["supporting_papers"], normalize_name(item["statement"])),
    )[:50]
