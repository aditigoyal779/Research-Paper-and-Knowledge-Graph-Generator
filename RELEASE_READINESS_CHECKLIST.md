# ResearchGraph AI — Release Readiness Checklist

**Assessment date:** 2026-12-27  
**Decision:** **HOLD — not production-ready or production-certified**

Status definitions: **PASS** = executed successfully; **PARTIAL** = only some paths/data sets verified; **BLOCKED** = requires credentials or infrastructure not available in this assessment; **NOT IMPLEMENTED** = product capability is absent.

## Verified in this assessment

- [x] **PASS** — Backend test suite: 74 passed; one third-party `fitz` deprecation warning.
- [x] **PASS** — Backend Ruff checks.
- [x] **PASS** — Frontend tests: 7 passed; lint, TypeScript typecheck, and production build succeeded; 12 routes generated.
- [x] **PASS** — Backend coverage instrumentation: 81.91% statement (2,871/3,505), 63.73% branch (636/998), 77.88% combined.
- [x] **PASS** — Public sign-up creates a private workspace with admin access, blocks duplicate/invalid signup, rate-limits registration, and establishes the browser session after success.
- [x] **PASS** — Isolated SQLite startup, Alembic migrations through `0005_login_attempt_buckets`, and readiness endpoint.
- [x] **PASS** — Authenticated browser E2E: login, PDF upload/list, analysis, graph, local indexing, extractive answer with source reference, protected route navigation, and logout.
- [x] **PASS** — Login abuse-control regression: persistent HMAC-keyed IP/account/IP-account buckets, `429`, `Retry-After`, window expiry recovery, and migration round-trip.
- [x] **PASS** — Self-service password change verifies the current password, enforces the length minimum, revokes other sessions, and is exposed on the authenticated account page.
- [x] **PASS** — Metadata-only imported paper detail skips the unsupported PDF-analysis request; analysis UI renders authors and all extracted evidence categories with page references.
- [x] **PASS** — Paper comparison API and UI include research problems, contributions, methods, datasets, evaluation metrics, and evidence-backed gaps; backend/frontend regressions pass.
- [x] **PASS** — Multi-paper answer tests verify query decomposition and evidence diversity; Claude citation tests reject unknown and uncited sentences.
- [x] **PASS** — Contextual local extraction covers additional named datasets/models and ranking metrics with page evidence; paper graph serialization stays within six SELECTs in its query-count regression.
- [x] **PASS** — Mobile sign-out control; logout returned `204`, revoked sessions persisted, and 360px viewport had no horizontal overflow.
- [x] **PASS** — One live OpenAlex result and one live arXiv result parsed without provider credentials.
- [x] **PASS** — `npm audit` returned zero advisories; Compose configuration validated with placeholders.
- [x] **PASS** — Previous duplicate-upload status and folder-membership query regressions remain covered by passing tests.

## Release blockers and open risks

- [ ] **BLOCKED — PostgreSQL/pgvector:** run migrations, login bucket upserts, PDF/index/search workflow, tenant isolation, backup/restore, and concurrent multi-replica tests against the actual production database.
- [ ] **BLOCKED — Neo4j:** run graph persistence/retrieval integration tests against the intended service and version.
- [ ] **BLOCKED — Claude:** live written-answer path and failure/cost/timeout behavior require approved Anthropic credentials.
- [ ] **BLOCKED — SMTP:** scheduled digest delivery, retry behavior, and delivery status require a test mail service and credentials.
- [ ] **PARTIAL — Scientific NLP/entity resolution:** current extraction is heuristic. Two-case seed F1 `1.00` is not representative evidence; define release thresholds on a representative labeled corpus.
- [ ] **PARTIAL — Citation stance:** SciCite lexical baseline accuracy `0.377`, macro-F1 `0.3497`; supporting/contrasting citation classification is **NOT IMPLEMENTED** in the product. Do not present provider citation totals as stance classifications.
- [ ] **PARTIAL — Graph and retrieval scale:** graph operations contain repeated per-entity/per-edge queries; no representative corpus load, throughput, p95/p99, or memory benchmarks were run.
- [ ] **OPEN — Dependency advisory:** Pillow `CVE-2026-137940` remains ignored by CI based on the documented text-only usage exception; re-evaluate upstream and formally accept or eliminate the risk.
- [ ] **OPEN — Trusted proxy setup:** configure trusted forwarded client-IP handling and the same `AUTH_SECRET_KEY` across replicas; validate throttling behind the actual gateway. Never trust arbitrary client-provided forwarding headers.
- [ ] **OPEN — Runtime matrix:** original audit used Python 3.14.2 and follow-up backend tests used Python 3.12.10; Node 26.14.0. CI targets Python 3.11 and Node 24. Require successful CI on those target runtimes before release.
- [ ] **OPEN — Deployment security/operations:** perform secret scanning, TLS/reverse-proxy review, penetration testing, alerting review, load testing, and a recovery drill.
- [ ] **OPEN — Coverage quality gate:** current backend combined coverage is 77.88%, branch coverage 63.73%; set justified thresholds and add frontend coverage instrumentation.
- [ ] **PARTIAL — Browser workflows:** extend authenticated E2E to source import, recommendations, author feed, notes, nested folders, researcher follow, comparison, analytics filters, and digest interactions.
- [ ] **OPEN — Account verification:** public registration currently does not verify email ownership; add verification if required by the production identity policy.

## Severity disposition

- **Critical:** none identified in the executed checks.
- **High:** missing login throttling was identified and fixed with shared-database counters; tests pass. Production proxy and PostgreSQL replica behavior remain unverified deployment items.
- **Medium:** unresolved Pillow advisory exception, scientific-quality evidence gaps, graph-scale risk, and absent production-service/load/recovery validation remain open.

**Release gate:** Do not deploy to production until every `BLOCKED` item is verified or formally accepted by the release and security owners, target-runtime CI passes, and deployment-specific security/performance/recovery evidence is recorded.

See [FINAL_TEST_REPORT.md](./FINAL_TEST_REPORT.md) for classifications, commands, exact outputs, coverage, and detailed limitations.
