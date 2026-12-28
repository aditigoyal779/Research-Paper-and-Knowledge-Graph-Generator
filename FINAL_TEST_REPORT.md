# ResearchGraph AI — Final Technical Audit and Test Report

**Audit date:** 2026-12-27  
**Release-check environment:** Windows; original release audit used Python 3.14.2; follow-up backend checks used the project virtual environment, Python 3.12.10; Node 26.14.0; Next.js 16.5.3; Vitest 5.1.2. CI targets Python 3.11 and Node 24; those exact target runtimes were not validated locally.  
**Verdict:** **Not production-ready / not production-certified.** Backend/frontend suites, coverage, live source queries, and authenticated browser E2E pass. The high-severity login-abuse gap was fixed with shared-database throttling. Release remains blocked on production database/service verification, representative scientific validation, an unresolved dependency advisory exception, and deployment-specific load/security/recovery evidence.

## 1. Executive summary

The project is a working research-paper application, not merely a UI prototype: this release check exercised authentication, PDF upload/extraction, heuristic analysis, evidence-linked graph construction, local embeddings, hybrid retrieval, extractive cited answers, live OpenAlex/arXiv search, and signed-in frontend navigation.

The follow-up implementation improved local scientific entity coverage, cross-paper evidence diversity, answer-sentence citation validation, and graph serialization query counts. It also added a self-service password-change route and account page; changing a password verifies the current password and revokes other sessions. The earlier fixes for duplicate-upload status, folder-list query growth, login throttling, and mobile sign-out remain in place.

Passing tests do **not** establish scientific accuracy, production-scale performance, or operational readiness. Claude-generated answers and SMTP delivery were not live-tested because credentials were unavailable. Live application E2E used isolated SQLite; PostgreSQL/pgvector and Neo4j were not started. One transitive dependency advisory remains documented and excepted in CI.

## 2. Project architecture audit

- **Backend:** FastAPI routes under `backend/app/api/v1`, SQLAlchemy models, Alembic migrations, Pydantic request/response schemas, and service modules for PDF processing, analysis, graph, retrieval, sources, and digests.
- **Frontend:** Next.js App Router with a dashboard, shared feature-page views, authentication provider, and feature-specific routes.
- **Data stores:** SQLite is used for local/development testing; PostgreSQL with pgvector and optional Neo4j are supported. Login-attempt counters share the SQL database across API replicas. Migration/ORM tests cover schema behavior, but production database services were not started.
- **Research pipeline:** PDF text extraction/OCR → heuristic scientific analysis → evidence-linked graph → chunking and BM25/local embeddings → hybrid retrieval and answer generation.
- **Integrations:** OpenAlex and arXiv source search; optional Claude answer generation and SMTP digest delivery.
- **Deployment:** Dockerfiles, Compose configuration, readiness/metrics support, CI, and PostgreSQL backup/restore tooling are present. Compose configuration was validated; the stack was not launched for this audit.
- **Architecture concerns:** Scientific analysis and entity resolution remain heuristic; graph construction still performs per-node/per-edge database operations that may scale poorly. Paper-graph serialization now batches its reads, but the repository has no measured corpus-scale performance baseline.

## 3. Features tested

| Feature | Classification | Evidence / limitation |
| --- | --- | --- |
| Backend API, migrations, authentication and tenant isolation | **PASS** | 74 backend tests pass; readiness/migrations and login/logout exercised; sign-up creates a private admin workspace, with duplicate validation and registration throttling tests. |
| PDF upload, extraction, OCR and page evidence | **PASS** | Browser uploaded a synthetic research PDF; OCR and validation paths pass unit tests. |
| Scientific entity/method/dataset/metric/finding extraction | **PARTIAL** | Local contextual patterns now capture named datasets/models and ranking metrics with page evidence. Extraction is still heuristic; the seed evaluation is not representative or a validated NLP model. Paper text is not sent to an external AI provider for extraction. |
| SQLite knowledge graph and visualization | **PARTIAL** | Browser graph build succeeded; graph serialization is bounded to six SELECTs in a query-count regression test. Only a one-paper synthetic browser corpus was exercised. Neo4j/PostgreSQL verification is blocked. |
| Local embeddings, hybrid retrieval and cross-paper extractive answer | **PASS** | Two-paper regression test verifies evidence from both papers; cross-paper intent balances selected passages. FastEmbed indexed a passage in E2E. Corpus-scale relevance is unverified. |
| Claude-written synthesis | **BLOCKED** | Anthropic credential unavailable; only extractive answer behavior was live-tested. |
| Claude answer citation checking | **PARTIAL** | Unit tests reject unknown and uncited sentence references; a live provider response was unavailable. Citation presence does not prove entailment. |
| OpenAlex/arXiv live search | **PASS** | One result from each provider parsed without provider credentials. |
| Metadata import, recommendations, author feed, nested collections and notes | **PARTIAL** | API/unit coverage and authenticated route rendering exist. Regression tests verify metadata-only detail does not call PDF analysis; all import/library flows were not browser-tested. |
| Paper analysis evidence display | **PASS** | Frontend test verifies authors, methodology, objectives, problems, findings, gaps, limitations, contributions, algorithms, datasets, metrics, and page evidence render from the analysis response. |
| Analytics and comparison | **PARTIAL** | API tests verify comparison evidence for problems, contributions, methods, datasets, metrics, and gaps; frontend tests verify side-by-side rendering. Broad filters and real-browser multi-paper workflow remain unverified. |
| Weekly digest generation | **PARTIAL** | Local generation logic has tests; scheduled production worker was not deployed. |
| Digest email delivery | **BLOCKED** | SMTP credentials and a mail service were unavailable. |
| Supporting/contrasting citation classification | **NOT IMPLEMENTED** | Product exposes provider citation counts only. SciCite evaluator is not a production feature. |
| PostgreSQL/pgvector and Neo4j deployments | **BLOCKED** | Compose configuration is valid, but services were not started. |
| Frontend sign-in, account creation, upload, analysis, graph, index, assistant, sign-out and password change | **PASS** | Browser E2E covers the upload-to-answer path; frontend tests cover account creation UI calling registration then sign-in; API tests verify signup creates a private admin workspace and login establishes an HTTP-only refresh-cookie session. |
| Protected frontend route navigation | **PARTIAL** | Seven signed-in routes were browser-tested; build emits 12 app routes including the new account-security route. |
| Responsive sign-out | **PASS** | Mobile sign-out was fixed; at 360px it is visible and logout succeeds without horizontal overflow. |
| Production performance, penetration and recovery certification | **BLOCKED** | No representative load, penetration, or recovery exercise was run. |

## 4. Backend test results

- **Pytest:** `74 passed`; one upstream `fitz` deprecation warning recommends using the `pymupdf` API. No backend test failures remain.
- **Ruff:** `ruff check app tests --select E4,E7,E9,F` passed.
- **Coverage:** 81.91% statement coverage; 63.73% branch coverage; 77.88% combined coverage for `backend/app` (2,871/3,505 statements; 636/998 branches; 216 partial branches).
- **Migrations:** upgrade/downgrade regression tests pass through `0005_login_attempt_buckets`; isolated API startup applied all five revisions and readiness returned `200`.
- **Live browser E2E:** synthetic sign-in → PDF upload/list → paper analysis → graph build → FastEmbed index → assistant answer/reference → sign-out. Logout returned `204`, and the database recorded revoked sessions.
- **Source integrations:** one result parsed from each live provider with no provider credentials. These checks do not test long-term availability or quotas.
- **Duplicate-upload behavior:** live testing first exposed a `201 Created` response when a duplicate was deduplicated to an existing record. The route now returns `200 OK` both for the normal duplicate lookup and the uniqueness-race recovery path; the focused test and full suite pass.
- **Login rate limiting:** both browser and bearer login paths use shared database buckets: 100/IP, 20/account email, and 5/IP-email pair per 15 minutes. Keys are HMACs; SQLite tests exercise blocking and recovery. PostgreSQL concurrency was not live-tested.
- **Password change:** authenticated users must provide their current password; the new password has a 12-character minimum, other active sessions are revoked, and the current session remains active. Wrong-current-password, too-short, old-password rejection, and successful re-login are covered.
- **Public registration:** creates a new user and private workspace atomically, grants the first member the admin role, normalizes email, generates a unique workspace slug, enforces the password minimum, and applies separate database-backed IP/email/IP-email throttles. Registration then establishes the normal browser session from the frontend. Duplicate registration, blank workspace, throttling, and subsequent cookie-based login are covered. Email ownership verification is not implemented.
- **Local extraction:** contextual matches supplement curated algorithm/dataset/metric terms while retaining source page and passage; this improves coverage but does not establish scientific accuracy.
- **Cross-paper answer selection:** comparative/across-studies intent and explicit multi-paper selection prioritize one high-ranked passage per paper before filling remaining answer slots.
- **Fixture note:** an initial disposable login test used an email address rejected by validation and returned `422`. The fixture was corrected to a valid example address and the live login/workflow then passed; this was not an application defect.

## 5. Frontend test results

- `npm test` (6 tests), `npm run lint`, `npm run typecheck`, and `npm run build` passed. New regressions cover metadata-only detail loading, analysis evidence display, and side-by-side comparison categories.
- Build emitted 12 routes: `/`, `/_not-found`, `/account`, `/analytics`, `/assistant`, `/compare`, `/discovery`, `/folders`, `/graph`, `/papers`, `/papers/[id]`, `/researchers`.
- Authenticated E2E covered login, PDF upload/list, analysis display, graph build, index, cited assistant answer, seven protected route navigations, and sign-out. Each tested route returned `200`.
- Ten app routes returned `200` unauthenticated and displayed the login gate. No uncaught JavaScript exceptions occurred.
- At 360px, document width equaled viewport width; mobile sign-out was visible after its fix. The browser tool also emitted a logout `requestFailed net::ERR_ABORTED` event despite capturing HTTP `204` and verifying persisted revocation; this harness event is disclosed.
- E2E used a disposable local account and generated synthetic PDF; no real credentials or user documents were used.

## 6. AI/ML pipeline results

- **PDF/OCR:** real text extraction was exercised live. The full unit suite also exercised OCR using generated scanned-PDF fixtures, OCR limits, OCR-disabled behavior, and unavailable-engine errors.
- **Scientific NLP:** extraction is local and rule-based/heuristic with spaCy author recognition plus contextual matches for named datasets, models, and ranking metrics; evidence page references are retained. It is not a validated scientific information-extraction model, and the user selected local-only extraction rather than transmitting paper text to an external AI provider.
- **Embeddings/retrieval:** FastEmbed ran locally; BM25 and hybrid retrieval returned evidence from the uploaded PDF. First-use model setup took about 19.7 seconds in the live test.
- **GraphRAG/answers:** cross-paper retrieval now diversifies evidence for comparison/across-studies intent; default answers remain extractive and return source passages. Claude is optional when configured; answer sentences without citations are rejected, but no live Claude request was possible. Citation presence proves only a reference number maps to retrieved evidence, not that the cited passage entails the claim.
- **Offline evaluations:** seed scientific evaluator achieved F1 `1.00` on only 2 cases (not representative); SciFact BM25 Recall@10 was `0.9105`; SciCite lexical baseline accuracy was `0.377` and macro-F1 `0.3497`, insufficient for dependable citation-stance classification. These are baseline evaluations, not product-quality certifications.

## 7. Database and knowledge graph results

- SQLAlchemy metadata and migration tests passed, including tenant and library behavior.
- The live SQLite workflow persisted the paper, analysis, index, and graph evidence sufficiently for subsequent search/answer operations.
- Folder listing previously issued a membership query per folder. Memberships are now loaded in one batched query; a regression test asserts one query for multiple folders.
- Login buckets are persisted in the SQL database and use HMAC keys; migration `0005` passed upgrade/downgrade testing. Live browser logout created revoked sessions.
- Neo4j and PostgreSQL/pgvector were **not** started or revalidated in this audit. Prior project work may have tested them, but those results are not treated as current audit evidence.
- Paper graph serialization reads nodes, edges, and aliases in batches; a regression test caps its SELECT count at six for a graph with multiple entities. Graph construction still performs per-node/per-edge lookups. Corpus-scale query count and response time remain unbenchmarked.

## 8. Security findings

| Severity | Finding | Status |
| --- | --- | --- |
| **Medium** | `pip-audit` found transitive Pillow advisory `CVE-2026-137940`, with no fix version reported by the audit. The application uses text embeddings and has no direct Pillow/PIL imports; CI documents a narrow exception for the unused image paths. | Open/accepted exception; recheck upstream and dependency resolution regularly. |
| **Medium (deployment configuration)** | Login throttling uses shared-database HMAC buckets. Deployments behind a reverse proxy must configure trusted proxy addresses and keep `AUTH_SECRET_KEY` identical across replicas. | Implemented; deployment configuration and PostgreSQL multi-replica behavior remain unverified. |
| **Medium** | No corpus-scale load test, penetration test, or recovery drill was performed. | Open; required before production certification. |
| **Medium** | Public account registration does not verify email ownership. | Implement a verification flow before deployments that require verified identities. |
| **Low** | No dedicated secret-scanning tool was run. Secret-bearing environment files were not inspected or included in the report. | Open verification item. |

Positive controls observed in code/tests include Argon2 password hashing, tenant membership checks, rotating/revocable refresh sessions, origin checks on browser-session endpoints, constrained CORS configuration, upload size/page/text limits, PDF validation, and ORM parameterization. Production startup requires an explicitly configured auth secret. This was a bounded code/test audit, not a destructive penetration test.

## 9. Performance findings

- **Fixed:** folder-list N+1 membership queries and per-node/per-edge reads in paper-graph serialization, covered by query-count regression tests.
- **Open:** graph construction still performs repeated node/edge/evidence lookups; profile and batch these before large libraries.
- **Observed:** first local embedding/index request took about 19.7 seconds, likely including cold model setup. This is a first-use latency consideration, not a steady-state benchmark.
- **Not measured:** throughput, p95/p99 latency, memory under large PDFs, concurrency, large-tenant database behavior, and API response times under load. No production performance claim is supported.

## 10. Bugs discovered

1. **Low — duplicate upload status was misleading.** Deduplication returned the original record with `201 Created`. Fixed to `200 OK` for both duplicate paths; focused and full tests pass.
2. **Medium — folder-list query count grew with folder count.** Fixed by batching membership retrieval; regression test confirms one membership query for multiple folders.
3. **High — login endpoints had no abuse limits.** Fixed with persisted SQLite/PostgreSQL upsert buckets, HMAC identifiers, three limits, expiry cleanup, migration `0005`, and `429`/recovery tests.
4. **Medium — mobile sign-out was hidden with the sidebar.** Fixed with a responsive top-bar control; browser E2E verified visibility, `204`, and session revocation.
5. **Low — first login-rate migration tests failed.** The legacy baseline dynamically created current metadata and created the new table before migration `0005`. Excluded the deferred table from that baseline; focused migration tests and the full suite now pass.
6. **Medium — no self-service password change existed.** Added an authenticated route and account page; the route verifies the current password, enforces the existing 12-character minimum, and revokes other sessions.
7. **Open performance risk — graph query growth.** Paper graph serialization is batched, but graph construction still performs per-entity operations and no scale threshold was measured.
8. **Open NLP quality limitation — fixed vocabulary missed novel datasets/models and ranking metrics.** Added conservative context patterns and common metric terms with page evidence; evaluation remains heuristic and needs a representative labeled corpus.
9. **Medium — complex answers could over-select one paper and accept uncited Claude sentences.** Comparative queries now prioritize source diversity; Claude output must cite every sentence and unknown references remain rejected.
10. **Medium — imported metadata-only papers attempted PDF analysis and returned an error in the detail view.** The page now skips analysis for records without PDF text; a frontend regression test verifies the metadata view and absence of an analysis request.
11. **Medium — comparison omitted detected research problems and contributions, and its feature view hid extracted methods, datasets, and metrics.** The API response/schema and comparison view now include those page-backed categories; backend and frontend regression tests cover them.
12. **Medium — no public sign-up flow existed.** Added a rate-limited registration endpoint that atomically provisions a private admin workspace, a sign-up/sign-in toggle in the frontend, and backend/frontend regression tests. Email verification remains unimplemented.

## 11. Fixes implemented

- Batched folder-paper membership loading in `backend/app/api/v1/library.py`, with a query-count test in `backend/tests/test_library.py`.
- Changed duplicate PDF responses in `backend/app/api/v1/papers.py` to `200 OK`, with a regression test in `backend/tests/test_api.py`.
- Added persistent HMAC-keyed login limits and migration `0005_login_attempt_buckets`, with blocking, recovery, and migration tests.
- Added a mobile sign-out control and verified logout in browser E2E.
- Expanded local contextual extraction for named datasets/models and ranking metrics while keeping source page evidence.
- Improved complex cross-paper query decomposition and passage diversity; tightened Claude citation validation to reject uncited sentences.
- Batched paper-graph node, edge, and alias serialization reads with a query-count regression test.
- Added authenticated password change with current-password verification, 12-character minimum, session revocation for other devices, account page, and regression tests.
- Added author evidence to the paper-analysis response and displayed the complete extracted evidence set on paper detail pages.
- Expanded the comparison response and UI with research problems and author contributions, plus visible algorithms/methods, datasets, and evaluation metrics with page evidence.
- Fixed metadata-only paper detail loading so it does not request analysis for a paper without extracted PDF text.
- Added public, rate-limited account creation: each signup gets a private workspace and admin membership; the frontend signs in immediately after successful creation.
- Added `pytest-cov` and line/branch coverage reporting to CI.
- Updated `docs/implementation-roadmap.md` to reflect current source import, digest, metadata analytics, and optional Claude capabilities and to distinguish those features from production certification.
- Existing worktree changes were preserved; no unrelated files or databases were reverted or deleted.

## 12. Tests passed and failed

- **Passed:** backend 74/74; Ruff; frontend lint; frontend typecheck; frontend tests 7/7; frontend production build (12 routes); npm audit; configured Python audit (one advisory ignored); Compose config validation; live OpenAlex/arXiv queries; authenticated browser E2E; login-limit/password-change/account-registration tests; metadata-only detail, analysis-display, comparison, extraction, retrieval, and graph regressions.
- **Transient failures fixed:** the first focused migration run had 2 failures because revision `0001` created the new table before `0005`; after excluding the deferred table, all 5 focused login/session/migration tests passed. Initial `pytest --cov` failed because pytest-cov options were unavailable; the dependency was added and coverage then ran. The first mobile logout E2E could not find a visible sign-out control; after the UI fix it was visible and the API returned `204`.
- During this final iteration, initial frontend assertions used singular text queries for evidence that is intentionally rendered more than once; the test selectors were corrected, and the final frontend run passed all 6 tests. No application failure remains from those runs.
- **Outstanding test failures:** none in the final backend/frontend test runs.
- **Audit findings that are not test failures:** one Python dependency advisory is ignored by CI; Claude/SMTP credentials and production PostgreSQL/Neo4j infrastructure were unavailable; production load/security/recovery certification was not run.

## 13. Coverage report

Backend `backend/app` coverage, measured after the follow-up changes with pytest-cov branch tracking:

- Statements: **81.91%** (2,871 of 3,505 covered).
- Branches: **63.73%** (636 of 998 covered; 216 partial branches).
- Combined coverage: **77.88%**.
- Frontend coverage was not measured; Vitest coverage instrumentation is not configured.

This is not yet a release quality gate: no minimum is configured, `app/cli.py` is untested, and external-service/production database paths contribute to uncovered branches.

## 14. Known limitations

- Scientific entity, method, dataset, metric, finding, and gap extraction is heuristic; accuracy needs a larger, representative labeled evaluation.
- SciCite lexical stance baseline is weak; citation counts are provider counts and do not indicate supporting/contrasting citations.
- Claude answer generation and SMTP email delivery depend on secrets/provider configuration and were not live-tested.
- Source data quality, API quotas, DOI deduplication edge cases, and long-term provider reliability were not stress-tested.
- The authenticated browser run covered the primary upload-to-answer path, but not every library, discovery, digest, or comparison interaction.
- Production PostgreSQL/pgvector and Neo4j service behavior was not re-run in this audit.

## 15. Incomplete features / work remaining

- Verify login throttling against PostgreSQL with multiple API replicas and configure trusted proxy client IPs in the target deployment.
- Extend authenticated browser E2E to source import, researcher feed, nested-folder actions, comparisons, and publication filters.
- Run service-backed PostgreSQL/pgvector and Neo4j integration tests in CI or a controlled test environment.
- Test Claude and SMTP integrations with approved credentials, cost/time limits, and failure cases.
- Build representative labeled NLP/entity-resolution evaluations and improve the SciCite stance baseline before presenting it as a classifier.
- Profile and reduce graph query growth; run realistic load, large-file, and concurrency testing.
- Add frontend coverage, secret scanning, deployment TLS/reverse-proxy verification, alerting, and recovery drills.
- Resolve or periodically re-evaluate the Pillow advisory exception.

## 16. Deployment readiness assessment

**Suitable for:** local development, supervised demonstrations, and further controlled testing with configured secrets and source services.  
**Not suitable to declare production-ready:** the app-level login limits have SQLite test evidence but no PostgreSQL replica/proxy validation; scientific accuracy, full browser feature coverage, PostgreSQL/Neo4j deployment, load capacity, recovery, and deployment-specific security controls remain unverified. Production readiness requires completing or formally accepting the open Medium findings and the checklist below.

## 17. Recommended next steps

1. Validate the login throttling migration/upsert behavior on PostgreSQL across multiple replicas and configure trusted proxy addresses.
2. Extend authenticated Playwright coverage to discovery/import, notes/folders, researchers, comparison, and digest flows.
3. Add CI integration jobs for PostgreSQL/pgvector and Neo4j, including migrations, indexing, graph persistence, and retrieval.
4. Establish representative labeled scientific-extraction and entity-resolution evaluations; set release thresholds based on those datasets.
5. Profile graph operations on a realistic corpus, fix measured hotspots, and define latency/memory budgets.
6. Exercise Claude/SMTP integration failure modes and usage limits with approved credentials.
7. Add frontend coverage and secret scanning, review the Pillow advisory with each dependency update, and conduct deployment-specific security, load, and recovery testing.

## 18. Exact commands and observed results

Commands were run from the indicated project subdirectory unless a path is shown.

**Backend (from `backend`):**

```powershell
.\.venv\Scripts\python.exe -m pytest -q --cov=app --cov-branch --cov-report=term-missing
ruff check app tests --select E4,E7,E9,F
python -m app.services.scifact_evaluation
python -m app.services.scicite_evaluation
pip-audit -r requirements.txt --ignore-vuln CVE-2026-137940
```

Results: `74 passed, 1 warning in 11.50s`; Ruff `All checks passed!`; statement coverage 81.91%, branch coverage 63.73%, combined coverage 77.88% (2,871/3,505 statements; 636/998 branches; 216 partial branches); SciFact Recall@10 `0.9105`; SciCite accuracy `0.377`, macro-F1 `0.3497`; pip-audit `No known vulnerabilities found, 1 ignored` (historical audit result; not rerun in this final verification). The ignored Pillow advisory remains an open exception, not a clean bill of health. The follow-up backend test environment was Python 3.12.10.

Exact coverage totals were also read from the generated coverage data with `.\.venv\Scripts\python.exe -m coverage json -o $coverageJson`; the temporary JSON file was removed after extracting the totals.

The initial coverage invocation
`python -m pytest --cov=app --cov-report=term-missing` failed with “unrecognized arguments” because pytest-cov was missing. `pytest-cov>=6.0,<8.0` was then added to `backend/requirements.txt`, installed with the command above, and the final coverage command succeeded.

**Frontend (from `frontend`):**

```powershell
npm test
npm run lint
npm run typecheck
npm run build
```

Results: Vitest `2 passed` test files, `7 passed` tests in `1.72s`; lint and typecheck exited `0`; Next production build compiled successfully and generated all 12 routes listed in section 5. The separate dependency command `npm --prefix frontend audit --audit-level=low` reported `found 0 vulnerabilities` in the earlier audit; it was not rerun in this final verification.

**Compose validation (repository root):**

```powershell
docker compose --env-file .env.example -f infrastructure/docker-compose.yml config --quiet
```

Placeholder-only configuration validated. No Compose service was started.

**Live provider queries (from `backend`, with `OPENALEX_API_KEY` and `OPENALEX_MAILTO` explicitly empty):**

```python
from app.services.source_service import search_papers
for source in ("openalex", "arxiv"):
    results = search_papers(source, "graph neural networks", 1)
    print(f"{source}: {len(results)} parsed result(s)")
```

Observed: `openalex: 1 parsed result(s)` and `arxiv: 1 parsed result(s)`.

**Disposable authenticated browser E2E:**

- API: `python -m uvicorn app.main:app --host 127.0.0.1 --port 38291`, using an isolated SQLite DB, synthetic local account, and temporary uploads/model cache. Readiness returned `{"status":"ready","service":"ResearchGraph AI","graph_backend":"sqlite","local_nlp_model":"en_core_web_sm"}`; migrations advanced through `0005_login_attempt_buckets`.
- Frontend: `npm run dev -- --hostname 127.0.0.1 --port 33291`, with `NEXT_PUBLIC_API_URL=http://127.0.0.1:38291/api/v1`.
- Browser actions: sign in; upload generated one-page PDF; verify listing and extracted summary; build graph; index one passage with `BAAI/bge-small-en-v1.5`; ask “Which dataset is used in this study?”; verify an evidence-based answer/reference; navigate seven protected routes; sign out at 360px.
- Results: all tested routes returned `200`; index reported `1` passage; assistant returned `1` source passage; logout returned `204`; the isolated database showed revoked sessions; no uncaught JavaScript exceptions; 360px document width was 360px.
- First browser logout attempt exposed the hidden mobile sign-out control. The button was fixed and the repeated E2E verified visibility and logout. The browser tool also emitted `net::ERR_ABORTED` after capturing `204`; persisted revocation and the signed-out screen were verified.

## 19. Release-readiness checklist

The release decision and remaining checklist are maintained in
[RELEASE_READINESS_CHECKLIST.md](./RELEASE_READINESS_CHECKLIST.md). Current decision: **HOLD**.
