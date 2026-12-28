from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.core.config import settings

connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db() -> None:
    from app.models.identity import AuthSession, Tenant, TenantMembership, User  # noqa: F401
    from app.models.paper import Paper  # noqa: F401
    from app.models.graph import GraphNode, GraphEdge, GraphEvidence, GraphAlias, GraphSyncOutbox  # noqa: F401
    from app.models.retrieval import PaperChunk, PaperIndexState  # noqa: F401
    from app.models.library import FollowedResearcher, PaperFolder, PaperFolderItem, PaperNote, PaperUserState  # noqa: F401
    from app.models.weekly_digest import WeeklyDigest  # noqa: F401
    Base.metadata.create_all(bind=engine)
