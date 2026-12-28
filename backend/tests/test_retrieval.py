import hashlib

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.paper import Paper
from app.models.retrieval import PaperChunk, PaperIndexState


@pytest.fixture
def retrieval_client(tenant_test_context):
    client, test_sessions, tenant_id = tenant_test_context
    yield client, test_sessions, tenant_id


def test_hybrid_search_answer_and_reprocessing_invalidation(
    retrieval_client,
    monkeypatch,
    tmp_path,
):
    from app.api.v1 import papers as papers_api
    from app.services import retrieval_service

    client, test_sessions, tenant_id = retrieval_client
    relevant_texts = [
        "[PAGE 1] We evaluate graph retrieval with a transformer on the Cora dataset and report accuracy.",
        "[PAGE 2] We evaluate graph retrieval with a BERT model on the PubMed dataset and measure macro F1.",
    ]
    paper_paths = []
    with test_sessions() as db:
        papers = []
        for index, extracted_text in enumerate(relevant_texts, start=1):
            pdf_path = tmp_path / f"paper-{index}.pdf"
            pdf_path.write_bytes(b"%PDF-test")
            paper_paths.append(pdf_path)
            papers.append(Paper(
                tenant_id=tenant_id,
                title=f"Graph retrieval study {index}",
                filename=f"paper-{index}.pdf",
                sha256=hashlib.sha256(f"paper-{index}".encode()).hexdigest(),
                storage_path=str(pdf_path),
                page_count=2,
                extracted_text=extracted_text,
                status="processed",
            ))
        db.add_all(papers)
        db.commit()
        paper_ids = [paper.id for paper in papers]

    def fake_embeddings(texts, *, query=False):
        if query:
            return [[1.0] + [0.0] * (settings.EMBEDDING_DIMENSIONS - 1) for _ in texts]
        return [
            ([1.0] + [0.0] * (settings.EMBEDDING_DIMENSIONS - 1))
            if "retrieval" in text.lower()
            else ([0.0, 1.0] + [0.0] * (settings.EMBEDDING_DIMENSIONS - 2))
            for text in texts
        ]

    monkeypatch.setattr(retrieval_service, "embed_texts", fake_embeddings)
    for paper_id in paper_ids:
        indexed = client.post(f"/api/v1/retrieval/papers/{paper_id}/index")
        assert indexed.status_code == 200
        assert indexed.json()["chunk_count"] == 1
        repeated = client.post(f"/api/v1/retrieval/papers/{paper_id}/index")
        assert repeated.status_code == 200
        assert repeated.json()["already_indexed"] is True

    from app.services.neo4j_graph import Neo4jGraphStore

    monkeypatch.setattr(settings, "GRAPH_BACKEND", "neo4j")
    monkeypatch.setattr(
        Neo4jGraphStore,
        "search_graph_entities",
        lambda self, query, limit=100, paper_ids=None: [],
    )
    configured_model = settings.EMBEDDING_MODEL
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", "different-model")
    incompatible_index = client.post(
        "/api/v1/retrieval/search",
        json={"query": "Cora dataset accuracy", "top_k": 8},
    )
    assert incompatible_index.status_code == 409
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", configured_model)

    search = client.post(
        "/api/v1/retrieval/search",
        json={"query": "Cora dataset accuracy", "top_k": 8},
    )
    assert search.status_code == 200
    assert search.json()["results"][0]["paper_id"] == paper_ids[0]
    assert search.json()["results"][0]["citation"]["quote"] == search.json()["results"][0]["text"]
    assert search.json()["retrieval_methods"][1] == "local_embedding_cosine"

    answer = client.post(
        "/api/v1/retrieval/answer",
        json={"query": "Which datasets and metrics are evaluated across these studies?", "top_k": 8},
    )
    assert answer.status_code == 200
    answer_body = answer.json()
    assert answer_body["answer_method"] == "extractive_citation_grounded"
    assert {citation["paper_id"] for citation in answer_body["citations"]} == set(paper_ids)
    assert [reference["number"] for reference in answer_body["references"]] == [1, 2]
    assert all(
        citation["quote"] == next(
            item["text"] for item in answer_body["evidence"]
            if item["chunk_id"] == citation["chunk_id"]
        )
        for citation in answer_body["citations"]
    )

    async def reprocessed_upload(_upload):
        return {
            "title": "Updated study",
            "filename": "paper-1.pdf",
            "sha256": hashlib.sha256(b"updated").hexdigest(),
            "storage_path": str(paper_paths[0]),
            "page_count": 1,
            "extracted_text": "[PAGE 1] Updated extracted text after reprocessing.",
        }

    monkeypatch.setattr(papers_api, "store_and_extract_pdf", reprocessed_upload)
    reprocessed = client.post(f"/api/v1/papers/{paper_ids[0]}/reprocess")
    assert reprocessed.status_code == 200
    with test_sessions() as db:
        assert not db.scalars(
            select(PaperChunk).where(PaperChunk.paper_id == paper_ids[0])
        ).all()
        assert db.get(PaperIndexState, paper_ids[0]) is None

    stale_search = client.post(
        "/api/v1/retrieval/search",
        json={"query": "graph retrieval", "paper_ids": [paper_ids[0]]},
    )
    assert stale_search.status_code == 409


def test_anthropic_answers_require_references_from_retrieved_evidence(monkeypatch):
    from app.services import retrieval_service

    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "test-key")
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return httpx.Response(
            200,
            json={"content": [{"type": "text", "text": "The study reports 92% accuracy [1]."}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(retrieval_service.httpx, "post", fake_post)
    answer = retrieval_service._generate_anthropic_answer(
        "What was the result?",
        [{
            "number": 1,
            "paper_title": "Graph study",
            "page": 4,
            "quote": "The study reports 92% accuracy.",
        }],
    )
    assert answer.endswith("[1].")
    assert captured["headers"]["x-api-key"] == "test-key"
    assert "untrusted quoted data" in captured["json"]["messages"][0]["content"]

    def hallucinating_post(url, **kwargs):
        return httpx.Response(
            200,
            json={"content": [{"type": "text", "text": "A result [3]."}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(retrieval_service.httpx, "post", hallucinating_post)
    with pytest.raises(retrieval_service.AnswerProviderError, match="could not be matched"):
        retrieval_service._generate_anthropic_answer(
            "What was the result?",
            [{
                "number": 1,
                "paper_title": "Graph study",
                "page": 4,
                "quote": "The study reports 92% accuracy.",
            }],
        )

    def uncited_post(url, **kwargs):
        return httpx.Response(
            200,
            json={
                "content": [{
                    "type": "text",
                    "text": "The study reports 92% accuracy [1]. It also evaluated recall.",
                }],
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(retrieval_service.httpx, "post", uncited_post)
    with pytest.raises(retrieval_service.AnswerProviderError, match="without a source citation"):
        retrieval_service._generate_anthropic_answer(
            "What was evaluated?",
            [{
                "number": 1,
                "paper_title": "Graph study",
                "page": 4,
                "quote": "The study reports 92% accuracy.",
            }],
        )


def test_complex_cross_paper_answers_diversify_evidence_and_split_contrasts(monkeypatch):
    from app.services import retrieval_service

    def result(chunk_id, paper_id, score):
        title = f"Paper {paper_id}"
        text = f"Evidence from paper {paper_id}."
        citation = {
            "paper_id": paper_id,
            "paper_title": title,
            "page": paper_id,
            "chunk_id": chunk_id,
            "quote": text,
        }
        return {
            "chunk_id": chunk_id,
            "paper_id": paper_id,
            "paper_title": title,
            "page": paper_id,
            "text": text,
            "score": score,
            "citation": citation,
        }

    candidates = [
        result("a", 1, 3.0),
        result("b", 1, 2.0),
        result("c", 2, 1.0),
    ]
    monkeypatch.setattr(
        retrieval_service,
        "search_chunks",
        lambda *args, **kwargs: {"results": candidates},
    )
    monkeypatch.setattr(
        retrieval_service,
        "_answer_references",
        lambda db, tenant_id, citations: citations,
    )
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")

    answer = retrieval_service.answer_research_query(
        object(),
        "Compare BERT versus GAT across studies",
        tenant_id=1,
        top_k=3,
    )

    assert answer["subqueries"][:3] == [
        "Compare BERT versus GAT across studies",
        "Compare BERT",
        "GAT across studies",
    ]
    assert [item["paper_id"] for item in answer["evidence"]] == [1, 2, 1]
    assert {item["paper_id"] for item in answer["citations"]} == {1, 2}


def test_chunking_preserves_page_reference_and_chunk_ids(monkeypatch):
    from app.services import retrieval_service

    monkeypatch.setattr(settings, "RETRIEVAL_CHUNK_SIZE", 320)
    monkeypatch.setattr(settings, "RETRIEVAL_CHUNK_OVERLAP", 40)
    text = (
        "[PAGE 4] " + "Graph retrieval uses evidence and provenance. " * 30
        + "[PAGE 5] Dataset evaluation reports accuracy. "
    )
    first = retrieval_service.chunk_document(text, paper_id=17)
    second = retrieval_service.chunk_document(text, paper_id=17)
    assert len(first) > 2
    assert [item["chunk_id"] for item in first] == [item["chunk_id"] for item in second]
    assert {item["page"] for item in first} == {4, 5}
    assert all(item["text"] for item in first)


def test_chunking_excludes_reference_section_and_following_pages():
    from app.services.retrieval_service import chunk_document

    text = (
        "[PAGE 1]\nThe paper evaluates graph retrieval and reports measurable results.\n"
        "[PAGE 2]\nReferences\nSmith, Jane. 2024. Evidence retrieval for research papers.\n"
        "[PAGE 3]\nJones, Alex. 2023. Graph-based methods and evaluation."
    )
    chunks = chunk_document(text, paper_id=29)
    assert chunks
    assert {item["page"] for item in chunks} == {1}
    assert "Smith" not in chunks[0]["text"]


def test_postgresql_semantic_query_compiles_to_vector_cosine_distance():
    from sqlalchemy import select
    from sqlalchemy.dialects.postgresql import dialect

    query = select(
        PaperChunk.embedding.cosine_distance([0.0] * settings.EMBEDDING_DIMENSIONS)
    )
    assert "<=>" in str(query.compile(dialect=dialect()))
