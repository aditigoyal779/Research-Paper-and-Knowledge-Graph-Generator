# Implementation Roadmap

1. **Ingestion foundation — implemented baseline:** PDF validation, bounded
   upload reads, hashing, page-aware extraction, and persistent records.
2. **Scientific analysis — implemented heuristic baseline:** page-aware rule
   extraction, local spaCy author recognition, methodology classification,
   evidence references, reading-order handling, and a small labeled seed
   evaluator. Representative accuracy evaluation remains open.
3. **Knowledge graph — implemented baseline:** tenant-scoped entity/alias
   resolution, evidence-backed relationships, SQL/Neo4j persistence, retry
   outbox, and visualization. Entity-resolution quality still needs labeled
   evaluation.
4. **Hybrid retrieval — implemented baseline:** page-preserving chunking,
   bibliography filtering, BM25, local embeddings, graph expansion, and rank
   fusion. PostgreSQL uses pgvector/HNSW for semantic candidate retrieval;
   SQLite remains a development backend.
5. **Research assistant — extractive baseline:** query decomposition,
   multi-paper retrieval, and answers assembled from exact cited passages.
   It does not generate synthesized scientific prose.
6. **Analytics — implemented baseline:** tenant-scoped library/index/graph
   overview, upload-time trends, topic counts, multi-paper comparisons, and
   evidence-linked recurring research-gap candidates. Publication-date trends
   are not provided because reliable publication metadata is not yet
   extracted.
7. **Production hardening — foundations implemented:** Argon2 password
   verification, local JWT sessions with refresh rotation and revocation,
   tenant membership enforcement, legacy-data migration, PostgreSQL/pgvector
   support, Dockerfiles/Compose, readiness checks, request IDs, Prometheus
   metrics, CI, and PostgreSQL backup/restore tooling.

The repository is **not production-certified**. The heuristic NLP and graph
resolution need larger labeled evaluations; retrieval needs realistic
corpus-scale profiling; and operational readiness still requires deployment
specifics such as TLS/reverse-proxy configuration, secret management,
penetration testing, load testing, recovery drills, alerting, and review of
applicable privacy and source-license requirements. The Compose stack is a
self-hosted starting point and binds published ports to localhost by default.
