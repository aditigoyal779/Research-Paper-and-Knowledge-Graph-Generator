import hashlib
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from app.core.config import settings
from app.models.graph import GraphNode, GraphEdge, GraphAlias, GraphEvidence
from app.models.paper import Paper
from app.models.retrieval import PaperChunk, PaperIndexState
from app.services.graph_service import normalize_name
from app.services.local_embeddings import embed_texts
from app.services.neo4j_graph import Neo4jGraphStore

TOKEN_PATTERN = re.compile(r"[\w]+(?:[-'][\w]+)*", re.UNICODE)
STOP_WORDS = {
    "about", "after", "again", "against", "all", "also", "and", "any", "are",
    "because", "been", "before", "being", "between", "both", "but", "can",
    "could", "did", "does", "each", "for", "from", "had", "has", "have",
    "how", "into", "its", "may", "might", "more", "most", "not", "our",
    "paper", "papers", "research", "should", "some", "such", "than", "that",
    "the", "their", "them", "then", "there", "these", "they", "this", "those",
    "through", "under", "using", "was", "were", "what", "when", "where",
    "which", "while", "with", "would", "you", "your",
}


class NoIndexedPapersError(ValueError):
    def __init__(self) -> None:
        super().__init__(
            "No papers are indexed with the configured embedding model. "
            "Index a paper first, or re-index papers after changing the model."
        )


class InvalidRetrievalRequest(ValueError):
    pass


class InvalidIndexSource(ValueError):
    pass


def tokenize(text: str) -> list[str]:
    return [
        token.lower()
        for token in TOKEN_PATTERN.findall(text)
        if token.lower() not in STOP_WORDS and len(token) > 1
    ]


def _split_page_text(text: str, page: int) -> list[dict[str, Any]]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    size = max(300, settings.RETRIEVAL_CHUNK_SIZE)
    overlap = min(max(0, settings.RETRIEVAL_CHUNK_OVERLAP), size // 3)
    pieces = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(". ", start + size // 2, end)
            if boundary >= start + size // 2:
                end = boundary + 1
            else:
                boundary = text.rfind(" ", start + size // 2, end)
                if boundary > start:
                    end = boundary
        passage = text[start:end].strip()
        if passage:
            pieces.append({"page": page, "text": passage})
        if end >= len(text):
            break
        next_start = max(start + 1, end - overlap)
        whitespace = text.find(" ", next_start, end)
        start = whitespace + 1 if whitespace >= 0 else next_start
    return pieces


def chunk_document(extracted_text: str, paper_id: int) -> list[dict[str, Any]]:
    chunks = []
    page_matches = list(re.finditer(
        r"\[PAGE\s+(\d+)\](.*?)(?=\[PAGE\s+\d+\]|\Z)",
        extracted_text,
        re.IGNORECASE | re.DOTALL,
    ))
    reference_start = next(
        (
            int(match.group(1))
            for match in page_matches
            if re.search(
                r"^\s*(?:references|bibliography|works cited)\s*$",
                match.group(2),
                re.IGNORECASE | re.MULTILINE,
            )
        ),
        None,
    )
    for match in page_matches:
        page = int(match.group(1))
        if reference_start is not None and page >= reference_start:
            continue
        chunks.extend(_split_page_text(match.group(2), page))

    for index, chunk in enumerate(chunks):
        content_hash = hashlib.sha256(chunk["text"].encode("utf-8")).hexdigest()
        chunk["chunk_index"] = index
        chunk["content_hash"] = content_hash
        chunk["chunk_id"] = hashlib.sha256(
            f"{paper_id}:{index}:{chunk['page']}:{content_hash}".encode("utf-8")
        ).hexdigest()
    return chunks


def index_paper(db: Session, paper: Paper) -> dict[str, Any]:
    source_chunks = chunk_document(paper.extracted_text, paper.id)
    if not source_chunks:
        raise InvalidIndexSource(
            "The paper has no indexable page-aware text; bibliography pages are excluded."
        )

    previous = db.scalars(
        select(PaperChunk)
        .where(PaperChunk.paper_id == paper.id)
        .order_by(PaperChunk.chunk_index)
    ).all()
    if (
        len(previous) == len(source_chunks)
        and all(chunk.embedding_model == settings.EMBEDDING_MODEL for chunk in previous)
        and [chunk.chunk_id for chunk in previous]
        == [item["chunk_id"] for item in source_chunks]
    ):
        return {
            "paper_id": paper.id,
            "chunk_count": len(previous),
            "embedding_model": settings.EMBEDDING_MODEL,
            "embedding_dimensions": settings.EMBEDDING_DIMENSIONS,
            "chunks": previous,
            "already_indexed": True,
        }

    vectors = embed_texts([chunk["text"] for chunk in source_chunks])
    if len(vectors) != len(source_chunks):
        raise RuntimeError("Chunk and embedding counts differ.")

    for old_chunk in previous:
        db.delete(old_chunk)
    db.flush()

    chunks = [
        PaperChunk(
            chunk_id=item["chunk_id"],
            paper_id=paper.id,
            chunk_index=item["chunk_index"],
            page=item["page"],
            text=item["text"],
            content_hash=item["content_hash"],
            embedding=vector,
            embedding_model=settings.EMBEDDING_MODEL,
        )
        for item, vector in zip(source_chunks, vectors)
    ]
    db.add_all(chunks)
    state = db.get(PaperIndexState, paper.id)
    if state is None:
        state = PaperIndexState(
            paper_id=paper.id,
            embedding_model=settings.EMBEDDING_MODEL,
        )
        db.add(state)
    state.status = "ready"
    state.chunk_count = len(chunks)
    state.embedding_model = settings.EMBEDDING_MODEL
    state.indexed_at = datetime.now(timezone.utc)
    db.flush()
    return {
        "paper_id": paper.id,
        "chunk_count": len(chunks),
        "embedding_model": settings.EMBEDDING_MODEL,
        "embedding_dimensions": settings.EMBEDDING_DIMENSIONS,
        "chunks": chunks,
        "already_indexed": False,
    }


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def _bm25_scores(chunks: list[PaperChunk], query: str) -> dict[str, float]:
    query_terms = set(tokenize(query))
    if not chunks or not query_terms:
        return {}
    tokenized = {chunk.chunk_id: tokenize(chunk.text) for chunk in chunks}
    frequencies = {
        chunk_id: Counter(tokens)
        for chunk_id, tokens in tokenized.items()
    }
    document_frequency = Counter(
        term
        for terms in tokenized.values()
        for term in set(terms)
    )
    total_documents = len(chunks)
    average_length = sum(map(len, tokenized.values())) / total_documents
    scores = {}
    for chunk in chunks:
        terms = tokenized[chunk.chunk_id]
        score = 0.0
        for term in query_terms:
            term_frequency = frequencies[chunk.chunk_id][term]
            if not term_frequency:
                continue
            inverse_frequency = math.log(
                1
                + (total_documents - document_frequency[term] + 0.5)
                / (document_frequency[term] + 0.5)
            )
            denominator = term_frequency + 1.5 * (
                1 - 0.75 + 0.75 * len(terms) / max(average_length, 1)
            )
            score += inverse_frequency * term_frequency * 2.5 / denominator
        if score:
            scores[chunk.chunk_id] = score
    return scores


def _ranked_items(scores: dict[str, float]) -> list[tuple[str, float]]:
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def _graph_matches_sqlite(
    db: Session,
    query: str,
    tenant_id: int,
) -> tuple[dict[int, float], list[dict[str, Any]]]:
    query_terms = set(tokenize(query))
    if not query_terms:
        return {}, []
    evidence_rows = db.scalars(
        select(GraphEvidence)
        .join(Paper, Paper.id == GraphEvidence.paper_id)
        .where(Paper.tenant_id == tenant_id)
    ).all()
    relevant_node_ids = {
        item.node_id for item in evidence_rows if item.node_id is not None
    }
    relevant_edge_ids = {
        item.edge_id for item in evidence_rows if item.edge_id is not None
    }
    edges = db.scalars(
        select(GraphEdge).where(GraphEdge.id.in_(relevant_edge_ids))
    ).all() if relevant_edge_ids else []
    for edge in edges:
        relevant_node_ids.update((edge.source_id, edge.target_id))
    nodes = db.scalars(
        select(GraphNode).where(
            GraphNode.tenant_id == tenant_id,
            GraphNode.id.in_(relevant_node_ids),
        )
    ).all() if relevant_node_ids else []
    node_by_id = {node.id: node for node in nodes}
    aliases = db.scalars(
        select(GraphAlias).where(
            GraphAlias.tenant_id == tenant_id,
            GraphAlias.node_id.in_(relevant_node_ids),
        )
    ).all() if relevant_node_ids else []
    aliases_by_node: dict[int, list[str]] = defaultdict(list)
    for alias in aliases:
        aliases_by_node[alias.node_id].append(alias.alias)

    matches = {}
    for node in nodes:
        if node.entity_type == "Paper":
            continue
        names = [node.canonical_name, *aliases_by_node[node.id]]
        matching_terms = set()
        for name in names:
            matching_terms.update(set(tokenize(name)) & query_terms)
        if matching_terms:
            matches[node.id] = len(matching_terms)

    paper_scores: dict[int, float] = defaultdict(float)
    graph_evidence = []
    for edge in edges:
        matching_id = edge.source_id if edge.source_id in matches else edge.target_id if edge.target_id in matches else None
        if matching_id is None:
            continue
        neighbor_id = edge.target_id if matching_id == edge.source_id else edge.source_id
        neighbor = node_by_id.get(neighbor_id)
        if not neighbor:
            continue
        if neighbor.entity_type == "Paper":
            paper_id = (neighbor.properties or {}).get("paper_id")
            if isinstance(paper_id, int):
                paper_scores[paper_id] += matches[matching_id]
                graph_evidence.append({
                    "paper_id": paper_id,
                    "entity": node_by_id[matching_id].canonical_name,
                    "relation": edge.relation_type,
                })
    return dict(paper_scores), graph_evidence


def _graph_matches(
    query: str,
    db: Session,
    tenant_id: int,
    tenant_paper_ids: list[int],
) -> tuple[dict[int, float], list[dict[str, Any]]]:
    if settings.GRAPH_BACKEND.strip().lower() == "neo4j":
        matches = Neo4jGraphStore().search_graph_entities(
            query,
            limit=100,
            paper_ids=tenant_paper_ids,
        )
        scores: dict[int, float] = defaultdict(float)
        for item in matches:
            scores[item["paper_id"]] += item["matched_terms"]
        return dict(scores), matches
    return _graph_matches_sqlite(db, query, tenant_id)


def search_chunks(
    db: Session,
    query: str,
    tenant_id: int,
    top_k: int = 10,
    paper_ids: list[int] | None = None,
) -> dict[str, Any]:
    query = re.sub(r"\s+", " ", query).strip()
    if len(query) < 3:
        raise InvalidRetrievalRequest("Query must contain at least 3 non-whitespace characters.")
    if not 1 <= top_k <= 50:
        raise InvalidRetrievalRequest("top_k must be between 1 and 50.")

    is_postgresql = db.get_bind().dialect.name == "postgresql"
    statement = (
        select(PaperChunk)
        .join(Paper, Paper.id == PaperChunk.paper_id)
        .where(PaperChunk.embedding_model == settings.EMBEDDING_MODEL)
        .where(Paper.tenant_id == tenant_id)
        .order_by(PaperChunk.paper_id, PaperChunk.chunk_index)
    )
    if is_postgresql:
        statement = statement.options(defer(PaperChunk.embedding))
    if paper_ids:
        statement = statement.where(PaperChunk.paper_id.in_(paper_ids))
    chunks = db.scalars(statement).all()
    if not chunks:
        raise NoIndexedPapersError()

    query_vector = embed_texts([query], query=True)[0]
    keyword_scores = _bm25_scores(chunks, query)
    if is_postgresql:
        semantic_statement = (
            select(
                PaperChunk.chunk_id,
                PaperChunk.embedding.cosine_distance(query_vector),
            )
            .join(Paper, Paper.id == PaperChunk.paper_id)
            .where(
                Paper.tenant_id == tenant_id,
                PaperChunk.embedding_model == settings.EMBEDDING_MODEL,
            )
            .order_by(PaperChunk.embedding.cosine_distance(query_vector))
            .limit(min(max(top_k * 10, 100), 500))
        )
        if paper_ids:
            semantic_statement = semantic_statement.where(
                PaperChunk.paper_id.in_(paper_ids)
            )
        semantic_scores = {
            chunk_id: 1.0 - float(distance)
            for chunk_id, distance in db.execute(semantic_statement)
        }
    else:
        semantic_scores = {
            chunk.chunk_id: cosine_similarity(query_vector, chunk.embedding)
            for chunk in chunks
        }

    tenant_paper_ids = db.scalars(
        select(Paper.id).where(Paper.tenant_id == tenant_id)
    ).all()
    graph_paper_scores, graph_evidence = _graph_matches(
        query,
        db,
        tenant_id,
        tenant_paper_ids,
    )
    graph_chunk_scores = {
        chunk.chunk_id: graph_paper_scores.get(chunk.paper_id, 0.0)
        for chunk in chunks
        if chunk.paper_id in graph_paper_scores
    }
    ranked_lists = [
        _ranked_items(keyword_scores),
        _ranked_items(semantic_scores),
        _ranked_items(graph_chunk_scores),
    ]
    fused: dict[str, float] = defaultdict(float)
    ranks: dict[str, dict[str, int]] = defaultdict(dict)
    for method, ranked in zip(("keyword", "semantic", "graph"), ranked_lists):
        for rank, (chunk_id, _) in enumerate(ranked, start=1):
            fused[chunk_id] += 1 / (60 + rank)
            ranks[chunk_id][method] = rank

    chunks_by_id = {chunk.chunk_id: chunk for chunk in chunks}
    selected_ids = sorted(
        fused,
        key=lambda chunk_id: (-fused[chunk_id], chunk_id),
    )[:top_k]
    paper_cache: dict[int, Paper | None] = {}
    results = []
    for chunk_id in selected_ids:
        chunk = chunks_by_id[chunk_id]
        if chunk.paper_id not in paper_cache:
            paper_cache[chunk.paper_id] = db.get(Paper, chunk.paper_id)
        paper = paper_cache[chunk.paper_id]
        results.append({
            "chunk_id": chunk.chunk_id,
            "paper_id": chunk.paper_id,
            "paper_title": paper.title if paper else "Unknown paper",
            "page": chunk.page,
            "text": chunk.text,
            "score": fused[chunk_id],
            "keyword_score": keyword_scores.get(chunk_id, 0.0),
            "semantic_score": semantic_scores.get(chunk_id, 0.0),
            "graph_score": graph_chunk_scores.get(chunk_id, 0.0),
            "rankings": ranks.get(chunk_id, {}),
            "citation": {
                "paper_id": chunk.paper_id,
                "paper_title": paper.title if paper else "Unknown paper",
                "page": chunk.page,
                "chunk_id": chunk.chunk_id,
                "quote": chunk.text,
            },
        })

    return {
        "query": query,
        "top_k": top_k,
        "retrieval_methods": ["bm25", "local_embedding_cosine", "graph_expansion", "reciprocal_rank_fusion"],
        "results": results,
        "graph_matches": graph_evidence,
    }


def decompose_query(query: str, max_parts: int = 4) -> list[str]:
    normalized = re.sub(r"\s+", " ", query).strip()
    parts = [normalized]
    clauses = re.split(r"\s+(?:and also|as well as|while|whereas|and)\s+", normalized, flags=re.IGNORECASE)
    if len(clauses) > 1:
        parts.extend(clause.strip(" ,;?.") for clause in clauses if len(clause.strip()) >= 3)
    for sentence in re.split(r"(?<=[?!.;])\s+", normalized):
        sentence = sentence.strip(" ,;?.")
        if len(sentence) >= 8:
            parts.append(sentence)
    unique = []
    seen = set()
    for part in parts:
        key = normalize_name(part)
        if key and key not in seen:
            unique.append(part)
            seen.add(key)
    return unique[:max_parts]


def answer_from_evidence(results: list[dict[str, Any]]) -> dict[str, Any]:
    if not results:
        return {
            "answer": "I could not find indexed passages that support an answer. Index relevant papers or broaden the question.",
            "citations": [],
        }

    citations = []
    for item in results:
        citation = item["citation"]
        if (
            citation["paper_id"] != item["paper_id"]
            or citation["paper_title"] != item["paper_title"]
            or citation["page"] != item["page"]
            or citation["chunk_id"] != item["chunk_id"]
            or citation["quote"] != item["text"]
        ):
            raise RuntimeError("Answer citation failed source validation.")
        citations.append(citation)
    evidence_lines = [
        f'- "{item["text"]}" [Paper {item["paper_id"]}, p. {item["page"]}]'
        for item in results
    ]
    answer = (
        f"Retrieved {len(results)} supporting passage(s) from "
        f"{len({item['paper_id'] for item in results})} paper(s). "
        "The following are source excerpts, not unsupported paraphrases:\n"
        + "\n".join(evidence_lines)
    )
    return {"answer": answer, "citations": citations}


def answer_research_query(
    db: Session,
    query: str,
    tenant_id: int,
    top_k: int = 8,
    paper_ids: list[int] | None = None,
) -> dict[str, Any]:
    subqueries = decompose_query(query)
    fused_results: dict[str, dict[str, Any]] = {}
    for subquery in subqueries:
        search = search_chunks(
            db,
            subquery,
            tenant_id=tenant_id,
            top_k=max(top_k, 8),
            paper_ids=paper_ids,
        )
        for result in search["results"]:
            existing = fused_results.get(result["chunk_id"])
            if existing is None:
                fused_results[result["chunk_id"]] = {**result, "query_matches": 1}
            else:
                existing["score"] += result["score"]
                existing["query_matches"] += 1
    results = sorted(
        fused_results.values(),
        key=lambda item: (-item["score"], -item["query_matches"], item["chunk_id"]),
    )[:top_k]
    generated = answer_from_evidence(results)
    return {
        "query": query,
        "subqueries": subqueries,
        "answer_method": "extractive_citation_grounded",
        "answer": generated["answer"],
        "citations": generated["citations"],
        "evidence": results,
    }
