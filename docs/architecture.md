# Architecture (target state)

## Current runnable slice
Browser -> Next.js -> FastAPI -> PDF validation / PyMuPDF -> SQLAlchemy -> SQLite.
Paper metadata, extracted text, graph cache and evidence are persisted in SQLite.
The graph storage adapter can write and read the knowledge graph in Neo4j when
`GRAPH_BACKEND=neo4j`; graph-store failures are surfaced and do not silently fall back.

## Graph model
- `ResearchEntity` nodes are deduplicated by entity type and normalized identity.
- `RELATED` relationships carry a typed relation name and page-level evidence.
- Paper identities use stable paper IDs; algorithms, datasets, metrics, and other
  typed entities can be shared across papers.
- Explicit long-form/acronym pairs are persisted as aliases, not fuzzy-merged.
- Corpus graph reads are bounded to a configurable number of nodes.

Graph extraction remains heuristic. Author extraction and semantic entity
resolution need curated evaluation before the graph should be treated as
authoritative.

## Target modular architecture
1. Acquisition: OpenAlex, arXiv, Crossref, Semantic Scholar and user PDFs.
2. Processing: parser adapters, section/reference extraction, page-aware chunking, provenance.
3. Scientific NLP: entity, relation, claim and finding extraction; entity resolution.
4. Knowledge graph: Neo4j nodes and typed, evidence-backed edges.
5. Retrieval: BM25/keyword + pgvector + graph traversal; reciprocal-rank fusion.
6. GraphRAG: query planning, evidence retrieval, synthesis and citation validation.
7. Analytics: topic evolution, comparisons, collaboration and research-gap hypotheses.
8. Product: Next.js dashboard, paper workspace, graph explorer and research assistant.

## Core design requirements
- Every extracted fact must retain paper ID, page, source span, extraction method/model, confidence and timestamp.
- Never treat a missing graph edge as proof that a research relationship does not exist.
- Keep source license and provenance metadata.
- LLM output must be schema-validated and citations checked against retrieved passages.
- Use provider abstractions so Claude is not hard-wired into ingestion or retrieval.
