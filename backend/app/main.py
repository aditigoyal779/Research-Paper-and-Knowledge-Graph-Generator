import json
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.v1.health import router as health_router
from app.api.v1.papers import router as papers_router
from app.api.v1.retrieval import router as retrieval_router
from app.api.v1.auth import router as auth_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.library import router as library_router
from app.api.v1.sources import router as sources_router
from app.db.migrations import migrate_database
from app.core.observability import HTTP_REQUESTS, HTTP_REQUEST_DURATION

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    migrate_database()
    yield

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description="Research paper ingestion and intelligence platform.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_observability(request: Request, call_next):
    supplied_id = request.headers.get("X-Request-ID")
    try:
        request_id = str(UUID(supplied_id)) if supplied_id else str(uuid4())
    except ValueError:
        request_id = str(uuid4())
    request.state.request_id = request_id
    started_at = perf_counter()
    response = await call_next(request)
    duration = perf_counter() - started_at
    route = request.scope.get("route")
    route_path = getattr(route, "path", "unmatched")
    status = str(response.status_code)
    HTTP_REQUESTS.labels(request.method, route_path, status).inc()
    HTTP_REQUEST_DURATION.labels(request.method, route_path).observe(duration)
    response.headers["X-Request-ID"] = request_id
    logger.info(json.dumps({
        "request_id": request_id,
        "method": request.method,
        "route": route_path,
        "status": response.status_code,
        "duration_ms": round(duration * 1000, 2),
    }))
    return response

app.include_router(health_router, prefix=settings.API_V1_PREFIX)
app.include_router(papers_router, prefix=settings.API_V1_PREFIX)
app.include_router(retrieval_router, prefix=settings.API_V1_PREFIX)
app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
app.include_router(analytics_router, prefix=settings.API_V1_PREFIX)
app.include_router(library_router, prefix=settings.API_V1_PREFIX)
app.include_router(sources_router, prefix=settings.API_V1_PREFIX)

if settings.METRICS_ENABLED:
    from prometheus_client import make_asgi_app

    app.mount("/metrics", make_asgi_app())

@app.get("/")
def root():
    return {"app": settings.APP_NAME, "docs": "/docs", "api": settings.API_V1_PREFIX}
