import io
import fitz
from app.core.config import Settings, settings
from app.models.paper import Paper
from app.services.neo4j_graph import Neo4jGraphStore

def make_pdf():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "A Study of Graph Retrieval for Scientific Literature")
    page.insert_text((72, 110), "Abstract: We investigate graph-based retrieval.")
    data = doc.tobytes()
    doc.close()
    return data

def test_default_cors_origins_allow_both_localhost_forms():
    assert Settings(_env_file=None).cors_origins == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

def test_health(tenant_test_context):
    client, _, _ = tenant_test_context
    with client:
        response = client.get(
            "/api/v1/health",
            headers={"X-Request-ID": "8f764c5e-93ed-4a7f-aa71-447e057d4e41"},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert response.headers["X-Request-ID"] == "8f764c5e-93ed-4a7f-aa71-447e057d4e41"
        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"


def test_readiness_fails_when_neo4j_credentials_are_missing(monkeypatch, tenant_test_context):
    client, _, _ = tenant_test_context
    monkeypatch.setattr(settings, "GRAPH_BACKEND", "neo4j")
    monkeypatch.setattr(settings, "NEO4J_PASSWORD", "")
    with client:
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 503
        assert response.json()["detail"] == "Neo4j graph store is unavailable."

def test_pdf_upload(tenant_test_context):
    client, _, _ = tenant_test_context
    with client:
        response = client.post(
            "/api/v1/papers/upload",
            files={"file": ("sample.pdf", io.BytesIO(make_pdf()), "application/pdf")},
        )
        assert response.status_code == 201
        assert response.json()["page_count"] == 1
        assert response.json()["sha256"]


def test_duplicate_pdf_upload_returns_existing_record(tenant_test_context):
    client, _, _ = tenant_test_context
    content = make_pdf()

    with client:
        first = client.post(
            "/api/v1/papers/upload",
            files={"file": ("first.pdf", io.BytesIO(content), "application/pdf")},
        )
        duplicate = client.post(
            "/api/v1/papers/upload",
            files={"file": ("renamed-copy.pdf", io.BytesIO(content), "application/pdf")},
        )

        assert first.status_code == 201
        assert duplicate.status_code == 200
        assert duplicate.json()["id"] == first.json()["id"]
        assert len(client.get("/api/v1/papers").json()) == 1


def test_scientific_analysis_endpoint(tenant_test_context):
    client, _, _ = tenant_test_context
    doc = fitz.open()
    page = doc.new_page()
    text = (
        "Jane Smith, Alex Lee\nAbstract: This paper aims to evaluate graph retrieval for scientific literature. "
        "The main problem is that existing approaches limited by incomplete "
        "cross-document evidence. We propose a transformer-based method and "
        "analyze the performance on the SQuAD dataset using accuracy and F1-score. "
        "We find that our method improves accuracy by 8 percent. "
        "More research is needed to confirm generalization. "
        "Our main contribution is an evidence-grounded retrieval framework. "
        "A limitation is that our evaluation is restricted to a single dataset."
    )
    page.insert_textbox((72, 72, 540, 720), text)
    pdf_bytes = doc.tobytes()
    doc.close()

    with client:
        upload = client.post(
            "/api/v1/papers/upload",
            files={"file": ("science.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert upload.status_code == 201
        paper_id = upload.json()["id"]

        response = client.get(f"/api/v1/papers/{paper_id}/analysis")
        assert response.status_code == 200

        analysis = response.json()["analysis"]
        assert analysis["reading_order"]["corrected"] is True
        assert analysis["reading_order"]["page_references_included"] is True
        assert analysis["research_objectives"]
        assert analysis["research_problems"]
        assert analysis["research_findings"]
        assert analysis["research_gaps"]
        assert analysis["limitations_and_future_work"]
        assert analysis["author_contributions"]
        assert analysis["algorithms_and_methods"]
        assert analysis["datasets"]
        assert analysis["evaluation_metrics"]
        assert {author["name"] for author in analysis["authors"]} == {
            "Jane Smith",
            "Alex Lee",
        }
        assert all(
            author["page"] == 1 and author["evidence"]
            for author in analysis["authors"]
        )
        assert analysis["author_extraction_method"] in {
            "local_spacy_person_ner",
            "regex_fallback",
        }
        assert all("page" in item for item in analysis["research_findings"])


def test_knowledge_graph_build_and_read(tenant_test_context):
    client, test_sessions, _ = tenant_test_context
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(
        (72, 72, 540, 720),
        "Graph Retrieval Research. "
        "This study aims to evaluate scientific retrieval. "
        "We use Bidirectional Encoder Representations from Transformers (BERT). "
        "We propose a transformer and use the SQuAD dataset with accuracy. "
        "We find that the method improves accuracy. "
        "Our main contribution is an evidence-grounded framework.",
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    with client:
        upload = client.post(
            "/api/v1/papers/upload",
            files={"file": ("graph.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert upload.status_code == 201
        paper_id = upload.json()["id"]

        build = client.post(f"/api/v1/papers/{paper_id}/graph/build")
        assert build.status_code == 200
        graph = build.json()
        assert graph["paper_id"] == paper_id
        assert graph["node_count"] >= 1
        assert graph["edge_count"] >= 1
        assert any(node["type"] == "Paper" for node in graph["nodes"])
        assert any(
            node["type"] == "Algorithm"
            and node["name"] == "Bidirectional Encoder Representations from Transformers"
            and "bert" in node["aliases"]
            for node in graph["nodes"]
        )
        assert any(edge["type"].startswith("HAS_") or edge["type"].startswith("USES_") for edge in graph["edges"])

        repeated_build = client.post(f"/api/v1/papers/{paper_id}/graph/build")
        assert repeated_build.status_code == 200
        assert repeated_build.json()["node_count"] == graph["node_count"]
        assert repeated_build.json()["edge_count"] == graph["edge_count"]

        read = client.get(f"/api/v1/papers/{paper_id}/graph")
        assert read.status_code == 200
        assert read.json() == graph

        corpus = client.get("/api/v1/papers/graph")
        assert corpus.status_code == 200
        assert any(node["type"] == "Paper" for node in corpus.json()["nodes"])

        db = test_sessions()
        paper = db.get(Paper, paper_id)
        paper.extracted_text = "[PAGE 1]\nThis paper aims to study data provenance."
        db.commit()
        db.close()

        rebuilt = client.post(f"/api/v1/papers/{paper_id}/graph/build")
        assert rebuilt.status_code == 200
        assert not any(
            node["type"] in {"Algorithm", "Dataset"}
            for node in rebuilt.json()["nodes"]
        )


def test_failed_neo4j_write_is_queued_for_retry(monkeypatch, tenant_test_context):
    client, _, _ = tenant_test_context
    monkeypatch.setattr(settings, "GRAPH_BACKEND", "neo4j")
    monkeypatch.setattr(settings, "NEO4J_PASSWORD", "test-password")

    def fail_write(self, graph):
        raise ValueError("test failure")

    monkeypatch.setattr(Neo4jGraphStore, "save_paper_graph", fail_write)
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(
        (72, 72, 540, 720),
        "This paper aims to evaluate a research graph. "
        "We find that evidence improves retrieval.",
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    with client:
        upload = client.post(
            "/api/v1/papers/upload",
            files={"file": ("retry-graph.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        )
        assert upload.status_code == 201
        paper_id = upload.json()["id"]
        failed = client.post(f"/api/v1/papers/{paper_id}/graph/build")
        assert failed.status_code == 503

        monkeypatch.setattr(
            Neo4jGraphStore,
            "save_paper_graph",
            lambda self, graph: graph,
        )
        retried = client.post(f"/api/v1/papers/{paper_id}/graph/sync")
        assert retried.status_code == 200
        assert retried.json()["paper_id"] == paper_id
