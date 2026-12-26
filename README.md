# ResearchGraph AI

AI-powered research paper intelligence, scientific knowledge graph and evidence-grounded research assistant.

## Current milestone
This repository starts with a runnable foundation:
- FastAPI backend
- PDF upload, validation, SHA-256 deduplication and text extraction
- SQLite persistence by default
- Paper listing and detail endpoints
- Next.js + TypeScript frontend starter
- Docker Compose stack for PostgreSQL/pgvector, Neo4j, API and frontend
- Pytest starter tests

Scientific analysis and evidence-backed knowledge graph construction are implemented as an explainable local baseline. They are heuristic and require evaluation and human review before production use.

## Prerequisites
- Python 3.11+
- Node.js 20+
- Git
- Optional: Docker Desktop (for infrastructure services)

## Backend (PowerShell)
```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m spacy download en_core_web_sm
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```
Open http://127.0.0.1:8000/docs

The backend CORS defaults allow both `localhost:3000` and `127.0.0.1:3000`.
If you already have a `.env` file from an older setup, update its
`CORS_ORIGINS` value to include both origins and restart the API.

The default database is SQLite, so Docker is not required for local development.
Development startup applies Alembic migrations automatically. Back up an
existing database before the first upgrade: legacy papers and graph records
are assigned to a `default` workspace. Then create its first administrator:
```powershell
python -m app.cli bootstrap-admin --email you@example.com --tenant-slug default
```
The CLI prompts for the password without echoing it. User registration is not
public; a workspace administrator provisions additional accounts through
`POST /api/v1/auth/users`.

The spaCy model runs locally for author-name recognition; if it is unavailable,
the graph response identifies when the deterministic fallback was used.

## Frontend (new terminal)
```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```
Open http://localhost:3000

## API
- `GET /api/v1/health`
- `GET /api/v1/health/ready`
- `POST /api/v1/auth/login`, `/api/v1/auth/refresh`, `/api/v1/auth/logout`
- `GET /api/v1/auth/me`
- `POST /api/v1/auth/users` (workspace administrator)
- `POST /api/v1/papers/upload` (multipart form field: `file`)
- `GET /api/v1/papers`
- `GET /api/v1/papers/{paper_id}`
- `GET /api/v1/papers/{paper_id}/analysis`
- `POST /api/v1/papers/{paper_id}/reprocess`
- `POST /api/v1/papers/{paper_id}/graph/build`
- `POST /api/v1/papers/{paper_id}/graph/sync`
- `GET /api/v1/papers/{paper_id}/graph`
- `GET /api/v1/papers/graph?limit=500`
- `POST /api/v1/retrieval/papers/{paper_id}/index`
- `POST /api/v1/retrieval/search`
- `POST /api/v1/retrieval/answer`
- `GET /api/v1/analytics/overview?days=30`
- `POST /api/v1/analytics/compare` (2–10 paper IDs)
- `GET /api/v1/analytics/research-gaps?min_papers=2`
- `PATCH /api/v1/library/papers/{paper_id}/state` (private read/save/feedback state)
- `GET|POST /api/v1/library/papers/{paper_id}/notes`
- `PATCH|DELETE /api/v1/library/notes/{note_id}`
- `GET|POST /api/v1/library/folders`
- `PATCH|DELETE /api/v1/library/folders/{folder_id}`
- `PUT|DELETE /api/v1/library/folders/{folder_id}/papers/{paper_id}`
- `GET /api/v1/library/researchers`
- `PUT|DELETE /api/v1/library/researchers/{researcher_id}/follow`
- `GET /api/v1/library/feed`

Only health, login/refresh, and the root/docs endpoints are unauthenticated.
All paper, graph, retrieval, and analytics endpoints require a bearer access
token. The frontend keeps access and rotating refresh tokens in memory; after a
full page reload, sign in again. Access tokens are short-lived, refresh tokens
are stored hashed in the database and rotate on use, and logout revokes the
session. Tenant administrators can add workspace members without enabling
public registration.

Index a paper before searching it. The first indexing request downloads the
configured FastEmbed model into `EMBEDDING_CACHE_DIR` (by default
`../data/models`, resolved relative to the project root); embeddings and paper
text remain on this machine. Indexing is repeatable, preserves PDF page references, and is
invalidated when the paper is reprocessed; detected reference-list pages are
excluded from indexing. Search combines BM25 keyword
ranking, local embedding cosine similarity, one- or two-hop graph expansion,
and reciprocal-rank fusion. Neo4j is used for graph expansion when selected;
the chunk and embedding index remains in SQL.

Example search/answer request:
```json
{
  "query": "Which datasets and evaluation metrics are used for graph retrieval?",
  "top_k": 8
}
```
Send this body to `/api/v1/retrieval/search` or `/api/v1/retrieval/answer`.
Search results and answers include the exact passage, paper ID, and PDF page.
The answer endpoint is intentionally extractive: it returns retrieved source
excerpts and citations instead of inventing a paraphrased answer with an
unconfigured external language model. Every paper must be indexed before it
can contribute evidence.

## Research workspace dashboard
After sign-in, the dashboard provides a searchable paper feed, weekly additions,
on-demand evidence summaries, and direct actions to index papers or open their
knowledge graph. The graph opens in an interactive dark canvas with entity
search, zoom, relationship filters, and source-page evidence. Analytics include
paper activity, graph-derived methods/datasets/metrics, and recurring-gap
candidates. The research assistant returns source passages with paper and page
citations; selecting papers in the feed enables side-by-side comparison.
Use `Ctrl+K` to focus paper search, and the top-bar control to switch themes.
The Collections view provides user-private folders, saved/read state, and
paper notes. The Researchers view follows authors discovered in this tenant's
paper graph and builds a local feed with author-page evidence; it does not query
external publication services. These personal actions are isolated between
members of the same workspace.
The standalone authenticated workspace routes are `/papers`, `/papers/{id}`,
`/graph`, `/assistant`, `/compare`, `/analytics`, `/researchers`, and `/folders`.
Authentication is shared across client-side navigation; a full page reload
requires signing in again because tokens remain in memory.

## Phase 2 scientific analysis
The analysis endpoint provides page-aware, rule-based extraction for:
- research objectives and problems
- findings and author contributions
- research gaps and limitations/future work
- methodology classification
- algorithms, datasets and evaluation metrics
- evidence provenance and page references
- corrected PDF reading order for full-width and two-column layouts

Run the small labeled seed regression set from `backend` with:
```powershell
.\.venv\Scripts\python.exe -m app.services.scientific_evaluation
```
It reports exact-evidence precision/recall/F1 and page-reference accuracy.
The seed set is intentionally small and tests explicit trigger patterns; it
is not a representative accuracy benchmark.

## Docker Compose deployment
From the repository root:
```powershell
Copy-Item .env.example .env
# Set distinct, URL-safe random values for POSTGRES_PASSWORD, NEO4J_PASSWORD,
# and AUTH_SECRET_KEY in .env before starting services.
docker compose --env-file .env -f infrastructure/docker-compose.yml up -d --build
```
Generate secrets locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
The Compose profile includes the API, Next.js frontend, PostgreSQL/pgvector,
and Neo4j. Published ports are bound to localhost. Redis and MinIO are not
currently included or used by the application. Do not expose these
development-oriented bindings directly to the public internet.

For production, configure `AUTH_SECRET_KEY` explicitly, set unique database
passwords, provision TLS/reverse-proxy and network policy, and keep `AUTO_MIGRATE=false`.
The container applies `alembic upgrade head` before starting the API, and
readiness checks reject outdated schemas. The API supports PostgreSQL with a
native pgvector HNSW cosine index; SQLite remains useful for local development
and isolated tests. Neo4j must be reachable before graph operations. Graph
writes are queued in a SQL outbox and can be retried through the sync endpoint.
The API does not silently fall back to SQLite.

Before applying schema changes to an existing installation, make a verified
backup. PostgreSQL custom-format backups and guarded restores can be performed
with:
```powershell
.\infrastructure\db-maintenance.ps1 -Action backup
.\infrastructure\db-maintenance.ps1 -Action restore -Path .\backups\researchgraph-YYYYMMDD-HHMMSS.dump -ConfirmRestore
```
Restore replaces database objects; stop the API first and verify the backup
before confirming. Protect backup files as sensitive research data.

The knowledge graph supports corpus-wide views. Entity names are normalized
across papers, and explicit long-form (ACRONYM) definitions are recorded as
typed aliases. Evidence retains paper ID, page, and passage. These are
deterministic extraction/resolution rules, not semantic identity guarantees.

## Environment and secrets
Copy `.env.example` to `.env`. Never commit API keys, database passwords,
signing keys, or backups.

## Roadmap
1. Reliable ingestion and document provenance — implemented baseline
2. Scientific analysis — heuristic extraction implemented; a small labeled seed evaluator is included, but representative quality evaluation remains
3. Knowledge graph — SQL/Neo4j graph persistence, provenance and visualization implemented; entity-resolution evaluation remains
4. Hybrid retrieval — local embedding index, BM25, cosine similarity, graph expansion and rank fusion implemented
5. Research assistant — query decomposition and extractive, citation-validated multi-paper evidence responses implemented
6. **Private research library — implemented baseline:** personal saved/read
  state, feedback, notes, folders, followed researchers, and evidence-linked
  workspace-local recommendations.
7. **Analytics — implemented baseline:** tenant-scoped upload-time trends,
  knowledge-graph topic counts, multi-paper comparisons, and evidence-linked
  recurring-gap candidates. Publication-year trends are not claimed because
  publication metadata is not yet reliably extracted.
8. **Production foundations — implemented, not certified:** local JWT
  authentication, workspace membership isolation, migrations/backfill,
  PostgreSQL/pgvector support, Dockerfiles/Compose, request IDs/metrics, and
  PostgreSQL backup/restore tooling. External penetration testing, realistic
  load testing, recovery drills, and deployment-specific TLS/network review
  remain required before production claims.

## Research integrity
Research-gap outputs are hypotheses, not proof that a topic has never been
studied. Extraction, entity resolution and retrieval are not yet validated
against a sufficiently large labeled benchmark, and performance on a
synthetic/few-paper test set does not establish scientific accuracy. Answers
cite source passages and retain provenance, but users must review the evidence.
PostgreSQL uses pgvector for indexed semantic candidate retrieval; BM25 and
graph fusion still process a bounded tenant corpus in application memory.
SQLite stores vectors as JSON for development. Respect source licenses and API
terms; do not assume an accessible PDF may be redistributed or used for model
training.
