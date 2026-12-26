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
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    if not 1 <= days <= 365:
        raise HTTPException(status_code=422, detail="days must be between 1 and 365.")

    total_papers = db.scalar(
        select(func.count(Paper.id)).where(Paper.tenant_id == principal.tenant_id)
    ) or 0
    indexed_papers = db.scalar(
        select(func.count(PaperIndexState.paper_id))
        .join(Paper, Paper.id == PaperIndexState.paper_id)
        .where(Paper.tenant_id == principal.tenant_id)
    ) or 0
    graph_analyzed_papers = db.scalar(
        select(func.count(distinct(GraphEvidence.paper_id)))
        .join(Paper, Paper.id == GraphEvidence.paper_id)
        .where(Paper.tenant_id == principal.tenant_id)
    ) or 0

    start_date = datetime.now(timezone.utc).date() - timedelta(days=days - 1)
    grouped_uploads = db.execute(
        select(func.date(Paper.created_at), func.count(Paper.id))
        .where(
            Paper.tenant_id == principal.tenant_id,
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
            Paper.tenant_id == principal.tenant_id,
            GraphNode.entity_type.in_(("Algorithm", "Dataset", "Metric")),
        )
        .group_by(GraphNode.id, GraphNode.canonical_name, GraphNode.entity_type)
        .order_by(func.count(distinct(GraphEvidence.paper_id)).desc(), GraphNode.canonical_name)
        .limit(25)
    ).all()

    return {
        "total_papers": total_papers,
        "indexed_papers": indexed_papers,
        "graph_analyzed_papers": graph_analyzed_papers,
        "upload_trend": upload_trend,
        "topics": [
            {"name": name, "category": category, "paper_count": count}
            for name, category, count in topics
        ],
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
            "research_findings": analysis["research_findings"],
            "research_gaps": analysis["research_gaps"],
            "limitations_and_future_work": analysis["limitations_and_future_work"],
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
