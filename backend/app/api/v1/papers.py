from io import BytesIO
import logging
from pathlib import Path
from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from neo4j.exceptions import Neo4jError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api.dependencies import Principal, get_current_principal
from app.db.session import get_db
from app.models.paper import Paper
from app.models.graph import GraphSyncOutbox
from app.models.retrieval import PaperChunk, PaperIndexState
from app.schemas.paper import PaperRead, PaperDetail
from app.services.pdf_service import store_and_extract_pdf
from app.services.scientific_analysis import analyze_paper
from app.services.graph_service import (
    KnowledgeGraphBuilder,
    extract_author_evidence,
    serialize_citation_network,
    serialize_corpus_graph,
    serialize_paper_graph,
)
from app.services.neo4j_graph import Neo4jGraphStore
from app.services.library_service import serialize_papers_with_library_state
from app.core.config import settings

router = APIRouter(prefix="/papers", tags=["papers"])
logger = logging.getLogger(__name__)


def _neo4j_enabled() -> bool:
    backend = settings.GRAPH_BACKEND.strip().lower()
    if backend not in {"sqlite", "neo4j"}:
        raise HTTPException(status_code=500, detail="GRAPH_BACKEND must be either 'sqlite' or 'neo4j'.")
    return backend == "neo4j"


def _neo4j_error() -> HTTPException:
    logger.exception("Neo4j graph operation failed")
    return HTTPException(
        status_code=503,
        detail="The Neo4j graph store is unavailable or misconfigured. Check graph service settings.",
    )


def _write_graph(db: Session, paper_id: int, graph: dict) -> dict:
    if not _neo4j_enabled():
        db.commit()
        return graph

    outbox = db.scalar(
        select(GraphSyncOutbox).where(GraphSyncOutbox.paper_id == paper_id)
    )
    if outbox is None:
        outbox = GraphSyncOutbox(paper_id=paper_id, payload=graph, attempts=0)
        db.add(outbox)
    outbox.payload = graph
    outbox.status = "pending"
    outbox.attempts = (outbox.attempts or 0) + 1
    outbox.last_error = None
    db.commit()

    try:
        result = Neo4jGraphStore().save_paper_graph(graph)
    except (Neo4jError, ValueError) as exc:
        outbox.last_error = type(exc).__name__
        db.commit()
        raise _neo4j_error() from None

    outbox.status = "synced"
    outbox.last_error = None
    db.commit()
    return result

def _get_tenant_paper(db: Session, paper_id: int, tenant_id: int) -> Paper | None:
    return db.scalar(
        select(Paper).where(
            Paper.id == paper_id,
            Paper.tenant_id == tenant_id,
        )
    )


@router.post("/upload", response_model=PaperRead, status_code=201)
async def upload_paper(
    response: Response,
    file: UploadFile = File(...),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    extracted = await store_and_extract_pdf(file)
    existing = db.scalar(
        select(Paper).where(
            Paper.tenant_id == principal.tenant_id,
            Paper.sha256 == extracted["sha256"],
        )
    )
    if existing:
        response.status_code = 200
        return existing
    paper = Paper(**extracted, tenant_id=principal.tenant_id)
    db.add(paper)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(Paper).where(
                Paper.tenant_id == principal.tenant_id,
                Paper.sha256 == extracted["sha256"],
            )
        )
        if existing is None:
            raise
        response.status_code = 200
        return existing
    db.refresh(paper)
    return paper

@router.get("", response_model=list[PaperRead])
def list_papers(
    limit: int = 50,
    offset: int = 0,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    papers = db.scalars(
        select(Paper)
        .where(Paper.tenant_id == principal.tenant_id)
        .order_by(Paper.created_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return serialize_papers_with_library_state(
        db,
        papers,
        principal.tenant_id,
        principal.user_id,
    )


@router.get("/graph")
def get_corpus_graph(
    limit: int = 500,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    if not 1 <= limit <= 1000:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 1000.")
    if _neo4j_enabled():
        tenant_paper_ids = db.scalars(
            select(Paper.id).where(Paper.tenant_id == principal.tenant_id)
        ).all()
        try:
            graph = Neo4jGraphStore().get_corpus_graph(
                limit=limit,
                paper_ids=tenant_paper_ids,
            )
        except (Neo4jError, ValueError):
            raise _neo4j_error() from None
    else:
        graph = serialize_corpus_graph(
            db,
            limit=limit,
            tenant_id=principal.tenant_id,
        )
    for node in graph.get("nodes", []):
        evidence = node.get("evidence", [])
        node.setdefault(
            "paper_count",
            len({item.get("paper_id") for item in evidence if item.get("paper_id") is not None}),
        )
    graph["citation_network"] = serialize_citation_network(
        db,
        principal.tenant_id,
        limit=limit,
    )
    return graph

@router.get("/{paper_id}", response_model=PaperDetail)
def get_paper(
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    paper = _get_tenant_paper(db, paper_id, principal.tenant_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    return {
        **serialize_papers_with_library_state(
            db,
            [paper],
            principal.tenant_id,
            principal.user_id,
        )[0],
        "extracted_text": paper.extracted_text,
    }


@router.post("/{paper_id}/reprocess", response_model=PaperRead)
async def reprocess_paper(
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    paper = _get_tenant_paper(db, paper_id, principal.tenant_id)

    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    if not paper.storage_path:
        raise HTTPException(
            status_code=404,
            detail="This paper is metadata-only and has no local PDF file.",
        )

    pdf_path = Path(paper.storage_path)

    if not pdf_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Original PDF file was not found on disk.",
        )

    content = pdf_path.read_bytes()

    upload = UploadFile(
        filename=paper.filename or "paper.pdf",
        file=BytesIO(content),
    )

    extracted = await store_and_extract_pdf(upload)

    paper.title = extracted["title"]
    paper.filename = extracted["filename"]
    paper.sha256 = extracted["sha256"]
    paper.storage_path = extracted["storage_path"]
    paper.page_count = extracted["page_count"]
    paper.extracted_text = extracted["extracted_text"]
    paper.status = "processed"

    db.execute(delete(PaperChunk).where(PaperChunk.paper_id == paper.id))
    index_state = db.get(PaperIndexState, paper.id)
    if index_state is not None:
        db.delete(index_state)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Another paper in this workspace already has the updated file contents.",
        ) from None
    db.refresh(paper)

    return paper

@router.get("/{paper_id}/analysis")
def analyze_uploaded_paper(
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    paper = _get_tenant_paper(db, paper_id, principal.tenant_id)

    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    if not paper.extracted_text:
        raise HTTPException(
            status_code=422,
            detail="No extracted text is available for this paper.",
        )

    analysis = analyze_paper(paper.extracted_text)
    analysis["authors"], analysis["author_extraction_method"] = extract_author_evidence(
        paper.extracted_text,
        paper.title,
    )

    return {
        "paper_id": paper.id,
        "paper_title": paper.title,
        "page_count": paper.page_count,
        "analysis": analysis,
    }


@router.post("/{paper_id}/graph/build")
def build_paper_graph(
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    paper = _get_tenant_paper(db, paper_id, principal.tenant_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if not paper.extracted_text:
        raise HTTPException(status_code=422, detail="No extracted text is available for this paper.")
    graph = KnowledgeGraphBuilder(db, paper).build()
    return _write_graph(db, paper.id, graph)


@router.post("/{paper_id}/graph/sync")
def retry_graph_sync(
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    if not _neo4j_enabled():
        raise HTTPException(status_code=409, detail="Graph sync retry is only needed with Neo4j enabled.")
    if _get_tenant_paper(db, paper_id, principal.tenant_id) is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    outbox = db.scalar(
        select(GraphSyncOutbox).where(GraphSyncOutbox.paper_id == paper_id)
    )
    if not outbox:
        raise HTTPException(status_code=404, detail="No queued graph payload exists for this paper.")
    outbox.status = "pending"
    outbox.attempts = (outbox.attempts or 0) + 1
    outbox.last_error = None
    db.commit()
    try:
        graph = Neo4jGraphStore().save_paper_graph(outbox.payload)
    except (Neo4jError, ValueError) as exc:
        outbox.last_error = type(exc).__name__
        db.commit()
        raise _neo4j_error() from None
    outbox.status = "synced"
    db.commit()
    return graph


@router.get("/{paper_id}/graph")
def get_paper_graph(
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    paper = _get_tenant_paper(db, paper_id, principal.tenant_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if _neo4j_enabled():
        try:
            return Neo4jGraphStore().get_paper_graph(paper_id)
        except (Neo4jError, ValueError):
            raise _neo4j_error() from None
    return serialize_paper_graph(db, paper_id)