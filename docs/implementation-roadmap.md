# Implementation Roadmap

1. **Ingestion foundation — implemented baseline:** PDF validation, bounded
   upload reads, hashing, page-aware extraction, and persistent records.
2. **Scientific analysis — implemented local heuristic baseline:** page-aware
   rule/context extraction, local spaCy author recognition, methodology
   classification, evidence references, reading-order handling, and a small
   labeled seed evaluator. Paper text is not sent to an external AI provider
   for extraction. Representative accuracy evaluation remains open.
3. **Knowledge graph — implemented baseline:** tenant-scoped entity/alias
   resolution, evidence-backed relationships, SQL/Neo4j persistence, retry
   outbox, paper/corpus views, and a citation network. Paper-graph
   serialization batches node/edge/alias reads; graph construction and
   entity-resolution quality still need scale profiling and labeled evaluation.
4. **Hybrid retrieval — implemented baseline:** page-preserving chunking,
   bibliography filtering, BM25, local embeddings, graph expansion, and rank
   fusion, including cross-paper evidence diversity for comparison intent.
   PostgreSQL uses pgvector/HNSW for semantic candidate retrieval; SQLite
   remains a development backend.
5. **Research assistant — citation-grounded baseline:** query decomposition,
   multi-paper retrieval, and extractive answers assembled from exact cited
   passages. When configured, Claude can generate a response; every answer
   sentence must cite a retrieved reference, and unknown citation numbers are
   rejected. Citation presence does not establish scientific correctness.
6. **Analytics — implemented baseline:** tenant-scoped library/index/graph
   overview, upload-time and publication-year trends, publication types,
   provider citation counts, topic counts, year/type filters, multi-paper
   comparisons, and evidence-linked recurring research-gap candidates.
   Publication metadata depends on imported source records; citation counts
   are provider counts, not supporting/contrasting citation classifications.
7. **Discovery and library — implemented baseline:** OpenAlex/arXiv search and
   metadata import, relevance-ranked recommendations, followed-author feeds,
   nested private folders, and a scheduled weekly digest. External-source
   availability and email delivery depend on provider/SMTP configuration.
8. **Production hardening — foundations implemented:** Argon2 password
   verification, local JWT sessions with refresh rotation and revocation,
   tenant membership enforcement, authenticated password change, legacy-data
   migration, PostgreSQL/pgvector
   support, Dockerfiles/Compose, readiness checks, request IDs, Prometheus
   metrics, CI, PostgreSQL backup/restore tooling, and database-backed login
   throttling. Deployment-specific trusted-proxy configuration, TLS/secrets/
   monitoring, penetration testing, load testing, and recovery certification
   remain deployment work.

The repository is **not production-certified**. The heuristic NLP and graph
resolution need larger labeled evaluations; retrieval needs realistic
corpus-scale profiling; and operational readiness still requires deployment
specifics such as TLS/reverse-proxy configuration, secret management,
penetration testing, load testing, recovery drills, alerting, and review of
applicable privacy and source-license requirements. The Compose stack is a
self-hosted starting point and binds published ports to localhost by default.
