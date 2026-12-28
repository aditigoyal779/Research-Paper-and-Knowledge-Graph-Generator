import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import Principal, get_current_principal
from app.db.session import get_db
from app.models.weekly_digest import WeeklyDigest
from app.schemas.paper import PaperRead
from app.schemas.sources import (
    RecommendationResponse,
    SourceImportRequest,
    SourceName,
    SourceSearchResponse,
    WeeklyDigestRead,
)
from app.services.library_service import serialize_papers_with_library_state
from app.services.source_service import (
    InvalidSourceRecord,
    fetch_paper,
    import_paper,
    recommend_recent_papers,
    search_papers,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/sources", tags=["scholarly sources"])


@router.get("/search", response_model=SourceSearchResponse)
def search_source(
    q: str = Query(min_length=2, max_length=300),
    source: SourceName = "openalex",
    limit: int = Query(default=10, ge=1, le=25),
    principal: Principal = Depends(get_current_principal),
):
    if not q.strip():
        raise HTTPException(status_code=422, detail="Search query cannot be blank.")
    try:
        results = search_papers(source, q, limit)
    except InvalidSourceRecord as exc:
        logger.warning("Paper source returned an invalid record: %s", exc)
        raise HTTPException(status_code=502, detail="The paper source returned invalid data.") from exc
    return {"source": source, "query": q, "results": results}


@router.get("/recommendations", response_model=RecommendationResponse)
def recommendations(
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=12, ge=1, le=25),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    try:
        return recommend_recent_papers(
            db,
            principal.tenant_id,
            days=days,
            limit=limit,
        )
    except InvalidSourceRecord as exc:
        logger.warning("Paper source returned an invalid record: %s", exc)
        raise HTTPException(status_code=502, detail="The paper source returned invalid data.") from exc


@router.get("/digests/latest", response_model=WeeklyDigestRead | None)
def latest_digest(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    digest = db.scalar(
        select(WeeklyDigest)
        .where(WeeklyDigest.tenant_id == principal.tenant_id)
        .order_by(WeeklyDigest.week_start.desc())
        .limit(1)
    )
    if digest is None:
        return None
    return WeeklyDigestRead(
        week_start=digest.week_start,
        generated_at=digest.generated_at,
        theme=digest.theme,
        results=digest.recommendations,
        email_status=digest.email_status,
    )


@router.post("/import", response_model=PaperRead, status_code=status.HTTP_201_CREATED)
def import_source_paper(
    request: SourceImportRequest,
    response: Response,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    try:
        source_record = fetch_paper(request.source, request.source_id)
    except InvalidSourceRecord as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    paper, created = import_paper(db, principal.tenant_id, source_record)
    if not created:
        response.status_code = status.HTTP_200_OK
    return serialize_papers_with_library_state(
        db,
        [paper],
        principal.tenant_id,
        principal.user_id,
    )[0]
