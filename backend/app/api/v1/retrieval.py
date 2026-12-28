import logging

from fastapi import APIRouter, Depends, HTTPException
from neo4j.exceptions import Neo4jError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import Principal, get_current_principal
from app.core.config import settings
from app.db.session import get_db
from app.models.paper import Paper
from app.schemas.retrieval import (
    AnswerResponse,
    IndexResponse,
    SearchRequest,
    SearchResponse,
)
from app.services.retrieval_service import (
    AnswerProviderError,
    InvalidIndexSource,
    InvalidRetrievalRequest,
    NoIndexedPapersError,
    answer_research_query,
    index_paper,
    search_chunks,
)

router = APIRouter(prefix="/retrieval", tags=["retrieval"])
logger = logging.getLogger(__name__)


def _check_graph_backend() -> None:
    if settings.GRAPH_BACKEND.strip().lower() not in {"sqlite", "neo4j"}:
        raise HTTPException(
            status_code=500,
            detail="GRAPH_BACKEND must be either 'sqlite' or 'neo4j'.",
        )


def _neo4j_unavailable() -> HTTPException:
    logger.exception("Neo4j graph retrieval failed")
    return HTTPException(
        status_code=503,
        detail="Neo4j graph retrieval is unavailable. Check graph service settings.",
    )


def _translate_retrieval_error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoIndexedPapersError):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


@router.post("/papers/{paper_id}/index", response_model=IndexResponse)
def index_paper_endpoint(
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    paper = db.scalar(
        select(Paper).where(
            Paper.id == paper_id,
            Paper.tenant_id == principal.tenant_id,
        )
    )
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    if not paper.extracted_text:
        raise HTTPException(status_code=422, detail="Paper has no extracted text to index.")
    try:
        indexed = index_paper(db, paper)
        db.commit()
    except InvalidIndexSource as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        key: indexed[key]
        for key in (
            "paper_id",
            "chunk_count",
            "embedding_model",
            "embedding_dimensions",
            "already_indexed",
        )
    }


@router.post("/search", response_model=SearchResponse)
def search_endpoint(
    request: SearchRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    _check_graph_backend()
    if request.paper_ids:
        existing_ids = set(
            db.scalars(
                select(Paper.id).where(
                    Paper.id.in_(request.paper_ids),
                    Paper.tenant_id == principal.tenant_id,
                )
            ).all()
        )
        missing = sorted(set(request.paper_ids) - existing_ids)
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"Paper(s) not found: {', '.join(map(str, missing))}.",
            )
    try:
        return search_chunks(
            db,
            request.query,
            tenant_id=principal.tenant_id,
            top_k=request.top_k,
            paper_ids=request.paper_ids,
        )
    except NoIndexedPapersError as exc:
        raise _translate_retrieval_error(exc) from exc
    except InvalidRetrievalRequest as exc:
        raise _translate_retrieval_error(exc) from exc
    except AnswerProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        if "NEO4J_PASSWORD" in str(exc):
            raise _neo4j_unavailable() from None
        raise
    except Neo4jError:
        raise _neo4j_unavailable() from None


@router.post("/answer", response_model=AnswerResponse)
def answer_endpoint(
    request: SearchRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    _check_graph_backend()
    if request.paper_ids:
        existing_ids = set(
            db.scalars(
                select(Paper.id).where(
                    Paper.id.in_(request.paper_ids),
                    Paper.tenant_id == principal.tenant_id,
                )
            ).all()
        )
        missing = sorted(set(request.paper_ids) - existing_ids)
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"Paper(s) not found: {', '.join(map(str, missing))}.",
            )
    try:
        return answer_research_query(
            db,
            request.query,
            tenant_id=principal.tenant_id,
            top_k=min(request.top_k, 20),
            paper_ids=request.paper_ids,
        )
    except NoIndexedPapersError as exc:
        raise _translate_retrieval_error(exc) from exc
    except InvalidRetrievalRequest as exc:
        raise _translate_retrieval_error(exc) from exc
    except ValueError as exc:
        if "NEO4J_PASSWORD" in str(exc):
            raise _neo4j_unavailable() from None
        raise
    except Neo4jError:
        raise _neo4j_unavailable() from None
