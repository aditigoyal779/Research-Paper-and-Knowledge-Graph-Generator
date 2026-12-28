# ResearchGraph AI

AI-powered research paper intelligence, scientific knowledge graph and evidence-grounded research assistant.

## Current milestone
The application now includes:
- FastAPI backend
- PDF upload, validation, SHA-256 deduplication and text extraction
- SQLite persistence by default
- Paper listing and detail endpoints
- Next.js + TypeScript research workspace
- Docker Compose stack for PostgreSQL/pgvector, Neo4j, API and frontend
- OpenAlex and arXiv search/import with metadata-only library records
- Optional Claude answers with numbered, evidence-validated references
- Ranked, weekly new-paper recommendations and citation-copy actions
- Publication-year/type and citation analytics with filters
- Evidence-backed concept clusters, adjustable graph detail/zoom, and an imported-paper citation network
- Private nested paper folders

Scientific analysis and evidence-backed knowledge graph construction are implemented as an explainable local baseline. They are heuristic and require evaluation and human review before production use.

## Prerequisites
- Python 3.11+
- Node.js 24+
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
The CLI prompts for the password without echoing it. The sign-in page also
offers public account creation: each new account starts a private workspace
with administrator access. Workspace administrators can add colleagues through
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
- `POST /api/v1/auth/session/login`, `/api/v1/auth/session/refresh`, `/api/v1/auth/session/logout` (browser cookie session)
- `POST /api/v1/auth/register` (creates a user and private administrator workspace; password must be at least 12 characters)
- `GET /api/v1/auth/me`
- `POST /api/v1/auth/password/change` (authenticated; verifies the current password and signs out other sessions)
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
- `GET /api/v1/sources/search?source=openalex&q=graph%20retrieval`
- `GET /api/v1/sources/recommendations?days=7`
- `GET /api/v1/sources/digests/latest`
- `POST /api/v1/sources/import` with `{"source":"openalex","source_id":"W123456"}`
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
token; scholarly source endpoints require authentication as well. Browser
sessions keep access tokens in memory and store rotating refresh
tokens only in a path-scoped, HttpOnly cookie; sessions resume after reload.
The cookie is Secure in production, uses SameSite Strict by default, and browser
session routes reject requests without an allowed Origin. Configure
`CORS_ORIGINS` for the exact frontend origin. For a cross-site frontend/API
deployment, set `AUTH_COOKIE_SAMESITE=none` and use HTTPS; this also enables the
Secure cookie flag. Legacy JSON login/refresh endpoints remain available for
non-browser clients and return refresh tokens in their response body. Access
tokens are short-lived, refresh tokens are stored hashed in the database and
rotate on use, and logout revokes the session. Tenant administrators can add
workspace members without enabling public registration.

## Scholarly sources and generated answers
OpenAlex is the default source; `OPENALEX_API_KEY` is optional for light usage
and `OPENALEX_MAILTO` may be set for polite pool access. arXiv searches use its
Atom API; arXiv requests are paced at one per three seconds per backend
process. Search results are bounded, and imports store metadata only; they do
not download or copy publisher PDFs. Imported records are marked
`metadata_only`, have no local PDF, and must be downloaded/uploaded separately
before local indexing or passage-based answers are available.

The discovery page shows live recommendations and a persisted weekly digest,
generated Mondays at 09:00 UTC by the `digest-worker` Compose service. Digest
results are workspace-scoped and visible in the app; email is sent individually
to active workspace members when `SMTP_HOST` and `SMTP_FROM_EMAIL` are set.
Configure `SMTP_USERNAME` and `SMTP_PASSWORD` together when authentication is
required. Without SMTP configuration, the in-app digest still works and its
email status is shown as not configured. Delivery failures are recorded on the
digest and logged by the worker. Run exactly one digest worker instance.
Citation counts are provider counts, not supporting/contrasting
classifications; those classifications require reliable citation-context data
that OpenAlex does not provide. The citation network links OpenAlex works only
when both the citing work and referenced work are in the local library.

Set `ANTHROPIC_API_KEY` to enable Claude-written answers. Without it, the
assistant remains extractive. When enabled, the question and up to 20 retrieved
passages are sent to Anthropic's Messages API; the app validates every
numbered citation against retrieved evidence and displays the corresponding
references. Provider failures or unmatched citations are shown as errors, not
presented as successful answers. Anthropic usage is billed by Anthropic. Keep
this data flow in mind before using private or sensitive papers.

PDF uploads are limited by `MAX_UPLOAD_MB`, `MAX_PDF_PAGES`,
`MAX_EXTRACTED_TEXT_CHARS`, and `MAX_OCR_PAGES`. Extraction runs outside the
async request loop, and the PDF is atomically stored only after parsing and
text validation succeed. Image-only pages use local Tesseract OCR
(`PDF_OCR_ENABLED`, `PDF_OCR_LANGUAGE`, `PDF_OCR_DPI`, and optional
`TESSDATA_PATH`); the Docker image includes English Tesseract data. The worker
rejects OCR work beyond its configured page limit. Password-protected,
malformed, oversized, and textless PDFs return explicit errors rather than
leaving a stored orphan.

Index a paper before searching it. The first indexing request downloads the
configured FastEmbed model into `EMBEDDING_CACHE_DIR` (by default
`../data/models`, resolved relative to the project root); embeddings and paper
text remain on this machine. In Docker, Hugging Face model-download files are
stored in the writable `/app/data/huggingface` volume so indexing works with
the container's read-only root filesystem. Indexing is repeatable, preserves
PDF page references, and is invalidated when the paper is reprocessed; detected
reference-list pages are excluded from indexing. Search combines BM25 keyword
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
Without `ANTHROPIC_API_KEY`, the answer endpoint is extractive and returns
source passages with citations. With a configured key, it can generate a
numbered-citation response and reference list from indexed evidence. Every
paper must be indexed before it can contribute passage evidence.

## Research workspace dashboard
After sign-in, the dashboard provides a searchable library, weekly additions,
on-demand evidence summaries, and direct actions to index papers or open their
knowledge graph. The discovery page searches OpenAlex/arXiv and refreshes an
in-app weekly recommendation digest. The graph supports metadata-topic
clusters, a workspace-local OpenAlex citation network, zoom/detail controls,
and source-page evidence. Analytics include publication metadata, provider
citation counts, research topics, filters, and recurring-gap candidates. The
research assistant returns source passages with paper and page citations;
selecting papers in the feed enables side-by-side comparison.
Use `Ctrl+K` to focus paper search, and the top-bar control to switch themes.
The Collections view provides user-private folders, saved/read state, and
paper notes. The Researchers view follows authors discovered in this tenant's
paper graph and builds a local feed with author-page evidence; it does not query
external publication services. These personal actions are isolated between
members of the same workspace.
The standalone authenticated workspace routes are `/papers`, `/papers/{id}`,
`/discovery`, `/graph`, `/assistant`, `/compare`, `/analytics`, `/researchers`,
`/folders`, and `/account`. Account security lets users change their password
after verifying the current password; other active sessions are revoked.
Authentication is shared across client-side navigation and refresh-cookie
session restoration survives a full page reload.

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
No full-text PDF corpus or gold annotations for scientific-analysis extraction
are included. Run that evaluation command on a properly licensed,
representative, manually annotated dataset before making extraction-accuracy
claims.

### SciFact retrieval benchmark
The licensed SciFact corpus is included under `data/evaluation/scifact/` with
its upstream license. It contains 5,183 research abstracts and 300 labeled
development claims with support/contradiction evidence. The abstracts are
licensed under ODC-By 1.0; the claim annotations are CC BY 4.0. The dataset is
attributed to Wadden et al., “Fact or Fiction: Verifying Scientific Claims”
(EMNLP 2020; [paper](https://arxiv.org/abs/2004.14974); [upstream data and
license](https://github.com/allenai/scifact)). The selected files came from
the upstream [data archive](https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz)
(SHA-256 `11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be`).

Run the offline retrieval evaluation from `backend` with:
```powershell
python -m app.services.scifact_evaluation
```
It measures BM25 evidence-document retrieval on the SciFact development split,
including separate recall for support and contradiction evidence. This is a
domain-specific abstract retrieval benchmark; it does not measure OCR,
full-text scientific extraction, graph/embedding ranking, or generated-answer
quality.

### SciCite citation-context benchmark
The official SciCite train, development, and test citation contexts are included
under `data/evaluation/scicite/` with the upstream Apache 2.0 license. The
release provides citation-intent labels and a smaller `label2` subset annotated
as `supportive`, `not_supportive`, or `cant_determine`. It is attributed to
Cohan et al., “Structural Scaffolds for Citation Intent Classification in
Scientific Publications” (NAACL 2019; [paper](https://arxiv.org/abs/1904.01608);
[upstream repository and data](https://github.com/allenai/scicite)). The
selected files came from the upstream
[data archive](https://s3-us-west-2.amazonaws.com/ai2-s2-research/scicite/scicite.tar.gz)
(SHA-256 `711ece2c4e61d116c8ae5bb07e9fbb2ee9ff7bba004b4cab7fbd0ac3af499193`).

Run the offline citation-context baseline from `backend` with:
```powershell
python -m app.services.scicite_evaluation
```
The evaluator uses BM25 nearest-neighbor label transfer on the official train
and test splits. This is a low-quality lexical baseline, and `not_supportive`
does not mean “contradictory.” The corpus is an evaluation resource only; it
does not supply citation contexts for a user's papers or justify product
stance counts.

## Docker Compose deployment
From the repository root:
```powershell
Copy-Item .env.example .env
# Set distinct, URL-safe random values for POSTGRES_PASSWORD, NEO4J_PASSWORD,
# and AUTH_SECRET_KEY in .env before starting services.
docker compose --env-file .env -f infrastructure/docker-compose.yml up -d --build
```
Generate secrets locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
The Compose stack includes the API, Next.js frontend, scheduled digest worker,
PostgreSQL/pgvector, and Neo4j. The worker publishes a weekly digest in-app;
set `SMTP_HOST`, `SMTP_FROM_EMAIL`, and (if required) `SMTP_USERNAME` and
`SMTP_PASSWORD` in `.env` to enable email delivery. `AUTO_MIGRATE` defaults
to `true` for this local Compose setup.
Published ports are bound to localhost. Redis and MinIO are not
currently included or used by the application. Do not expose these
development-oriented bindings directly to the public internet.

For production, configure `AUTH_SECRET_KEY` explicitly, set unique database
passwords, provision TLS/reverse-proxy and network policy, and set
`AUTO_MIGRATE=false`. Apply schema changes as a deployment step before starting
the API, for example with `docker compose --env-file .env -f infrastructure/docker-compose.yml run --rm backend alembic upgrade head`.
With automatic migrations disabled, API startup verifies the schema and fails
if it is not current. Readiness checks also reject outdated schemas. The API supports PostgreSQL with a
native pgvector HNSW cosine index; SQLite remains useful for local development
and isolated tests. Neo4j must be reachable before graph operations. Graph
writes are queued in a SQL outbox and can be retried through the sync endpoint.
The API does not silently fall back to SQLite.
For an external reverse proxy on the Compose host, configure it to serve the
frontend and route `/api/v1` to the backend; set `NEXT_PUBLIC_API_URL=/api/v1`
in `.env` so browser requests and the session cookie remain same-origin. Keep
all database, Neo4j, API, and frontend ports inaccessible from the public
internet except through the proxy. Do not set `AUTH_COOKIE_SAMESITE=none`
unless the frontend and API must be cross-site.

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

Frontend checks run from `frontend` with `npm run lint`, `npm run typecheck`,
and `npm test`. Backend checks run from `backend` with
`ruff check app tests --select E4,E7,E9,F` and
`python -m pytest -q --cov=app --cov-branch --cov-report=term-missing`.
The CI workflow also audits Python and npm dependencies before building.

The project is private/proprietary; no public redistribution license is
provided.

## Roadmap
1. Reliable ingestion and document provenance — implemented baseline
2. Scientific analysis — heuristic extraction implemented; a small labeled seed evaluator is included, but representative quality evaluation remains
3. Knowledge graph — SQL/Neo4j graph persistence, provenance and visualization implemented; entity-resolution evaluation remains
4. Hybrid retrieval — local embedding index, BM25, cosine similarity, graph expansion and rank fusion implemented
5. Research assistant — extractive responses by default; optional Claude-written answers with citation validation and a references panel
6. **Private research library — implemented baseline:** personal saved/read
  state, feedback, notes, nested folders, followed researchers, and
  evidence-linked workspace recommendations.
7. **Analytics — implemented baseline:** tenant-scoped upload trends,
  publication years/types and provider citation counts from imported metadata,
  filters, graph-derived topics, multi-paper comparisons, and evidence-linked
  recurring-gap candidates. Coverage depends on available source metadata.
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
