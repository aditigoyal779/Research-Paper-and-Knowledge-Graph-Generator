from fastapi import APIRouter
from fastapi import Depends, HTTPException
from neo4j.exceptions import Neo4jError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.db.migrations import schema_is_current
from app.services.graph_service import _load_local_nlp
from app.services.neo4j_graph import Neo4jGraphStore

router = APIRouter(tags=["system"])

@router.get("/health")
def health():
    return {"status": "ok", "service": settings.APP_NAME, "version": "0.1.0"}


@router.get("/health/ready")
def readiness(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Relational database is unavailable.") from None

    if not schema_is_current(db.connection()):
        raise HTTPException(
            status_code=503,
            detail="Database migrations are missing or outdated.",
        )

    graph_backend = settings.GRAPH_BACKEND.strip().lower()
    if graph_backend not in {"sqlite", "neo4j"}:
        raise HTTPException(status_code=503, detail="GRAPH_BACKEND is not configured correctly.")
    if graph_backend == "neo4j":
        try:
            Neo4jGraphStore().check_connectivity()
        except (Neo4jError, ValueError):
            raise HTTPException(status_code=503, detail="Neo4j graph store is unavailable.") from None

    return {
        "status": "ready",
        "service": settings.APP_NAME,
        "graph_backend": graph_backend,
        "local_nlp_model": settings.SPACY_MODEL if _load_local_nlp() else "regex_fallback",
    }
