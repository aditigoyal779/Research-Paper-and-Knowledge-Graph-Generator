import httpx
from sqlalchemy import select


def _openalex_work(work_id="W123456"):
    return {
        "id": f"https://openalex.org/{work_id}",
        "doi": "https://doi.org/10.5555/example",
        "title": "Evidence-grounded graph retrieval",
        "publication_year": 2025,
        "publication_date": "2025-04-12",
        "cited_by_count": 17,
        "type": "article",
        "authorships": [
            {"author": {"display_name": "A. Researcher"}},
        ],
        "abstract_inverted_index": {
            "Graph": [0],
            "retrieval": [1],
            "supports": [3],
            "research": [2],
        },
        "primary_location": {
            "landing_page_url": "https://example.org/paper",
            "pdf_url": "https://example.org/paper.pdf",
        },
        "topics": [{"display_name": "Information retrieval"}],
        "referenced_works": ["https://openalex.org/W654321"],
    }


def test_openalex_metadata_import_is_a_real_metadata_only_paper(
    tenant_test_context,
    monkeypatch,
):
    client, test_sessions, tenant_id = tenant_test_context

    def fake_get(url, **kwargs):
        assert url.endswith("/works/W123456")
        return httpx.Response(
            200,
            json=_openalex_work(),
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("app.services.source_service.httpx.get", fake_get)
    imported = client.post(
        "/api/v1/sources/import",
        json={"source": "openalex", "source_id": "https://openalex.org/W123456"},
    )
    assert imported.status_code == 201, imported.text
    paper = imported.json()
    assert paper["status"] == "metadata_only"
    assert paper["filename"] is None
    assert paper["sha256"] is None
    assert paper["source"] == "openalex"
    assert paper["publication_year"] == 2025
    assert paper["cited_by_count"] == 17
    assert paper["abstract"] == "Graph retrieval research supports"
    assert paper["authors"] == ["A. Researcher"]
    graph = client.get("/api/v1/papers/graph").json()
    topic = next(node for node in graph["nodes"] if node["name"] == "Information retrieval")
    assert topic["type"] == "Topic"
    assert topic["paper_count"] == 1
    assert topic["evidence"][0]["page"] is None

    repeated = client.post(
        "/api/v1/sources/import",
        json={"source": "openalex", "source_id": "W123456"},
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == paper["id"]
    assert client.post(
        f"/api/v1/papers/{paper['id']}/reprocess",
    ).status_code == 404
    with test_sessions() as db:
        from app.models.paper import Paper

        assert len(db.scalars(
            select(Paper).where(Paper.tenant_id == tenant_id)
        ).all()) == 1


def test_source_search_normalizes_openalex_records(tenant_test_context, monkeypatch):
    client, _, _ = tenant_test_context

    def fake_get(url, **kwargs):
        assert url.endswith("/works")
        assert kwargs["params"]["search"] == "graph retrieval"
        return httpx.Response(
            200,
            json={"results": [_openalex_work()]},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("app.services.source_service.httpx.get", fake_get)
    response = client.get(
        "/api/v1/sources/search",
        params={"source": "openalex", "q": "graph retrieval", "limit": 5},
    )
    assert response.status_code == 200, response.text
    result = response.json()["results"][0]
    assert result["source_id"] == "W123456"
    assert result["doi"] == "10.5555/example"
    assert result["referenced_works"] == ["https://openalex.org/W654321"]


def test_source_rate_limit_is_reported_to_the_user(tenant_test_context, monkeypatch):
    client, _, _ = tenant_test_context

    def rate_limited_get(url, **kwargs):
        return httpx.Response(
            429,
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("app.services.source_service.httpx.get", rate_limited_get)
    response = client.get(
        "/api/v1/sources/search",
        params={"source": "openalex", "q": "graph retrieval"},
    )
    assert response.status_code == 429
    assert "OPENALEX_API_KEY" in response.json()["detail"]


def test_arxiv_identifier_validation_rejects_arbitrary_urls():
    from app.services.source_service import InvalidSourceRecord, _arxiv_id

    assert _arxiv_id("https://arxiv.org/abs/2101.12345v2") == "2101.12345"
    try:
        _arxiv_id("https://attacker.example/payload")
    except InvalidSourceRecord:
        pass
    else:
        raise AssertionError("An arbitrary URL must not be accepted as an arXiv identifier.")


def test_arxiv_atom_record_normalizes_authors_dates_and_pdf_link():
    import xml.etree.ElementTree as ET

    from app.services.source_service import _arxiv_entry

    entry = ET.fromstring(
        '<entry xmlns="http://www.w3.org/2005/Atom" '
        'xmlns:arxiv="http://arxiv.org/schemas/atom">'
        "<id>https://arxiv.org/abs/2101.12345v2</id>"
        "<title> Graph retrieval systems </title>"
        "<summary> A study of graph retrieval. </summary>"
        "<published>2021-01-28T12:00:00Z</published>"
        "<author><name>A. Researcher</name></author>"
        '<category term="cs.IR"/>'
        '<link title="pdf" href="https://arxiv.org/pdf/2101.12345"/>'
        "<arxiv:doi>10.5555/example</arxiv:doi>"
        "</entry>"
    )
    result = _arxiv_entry(entry)
    assert result.source_id == "2101.12345"
    assert result.publication_year == 2021
    assert result.authors == ["A. Researcher"]
    assert result.topics == ["cs.IR"]
    assert result.pdf_url == "https://arxiv.org/pdf/2101.12345"
    assert result.doi == "10.5555/example"


def test_weekly_recommendations_rank_recent_matching_openalex_works(
    tenant_test_context,
    monkeypatch,
):
    client, test_sessions, tenant_id = tenant_test_context
    from app.models.paper import Paper

    with test_sessions() as db:
        db.add(Paper(
            tenant_id=tenant_id,
            title="Graph retrieval study",
            source="openalex",
            source_id="W111",
            topics=["Graph retrieval"],
            cited_by_count=5,
            status="metadata_only",
            authors=[],
            referenced_works=[],
        ))
        db.commit()

    def fake_get(url, **kwargs):
        assert kwargs["params"]["filter"].startswith("from_publication_date:")
        assert kwargs["params"]["per-page"] == 50
        return httpx.Response(
            200,
            json={"results": [_openalex_work("W222")]},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("app.services.source_service.httpx.get", fake_get)
    response = client.get("/api/v1/sources/recommendations?days=7&limit=5")
    assert response.status_code == 200, response.text
    result = response.json()["results"][0]
    assert result["source_id"] == "W222"
    assert "Graph retrieval" in result["why"]
    assert result["relevance_score"] > 0


def test_citation_network_links_only_imported_workspace_works(tenant_test_context):
    client, test_sessions, tenant_id = tenant_test_context
    from app.models.paper import Paper

    with test_sessions() as db:
        cited = Paper(
            tenant_id=tenant_id,
            title="Cited work",
            source="openalex",
            source_id="W654321",
            status="metadata_only",
            cited_by_count=10,
            authors=[],
            topics=[],
            referenced_works=[],
        )
        citing = Paper(
            tenant_id=tenant_id,
            title="Citing work",
            source="openalex",
            source_id="W123456",
            status="metadata_only",
            cited_by_count=1,
            authors=[],
            topics=[],
            referenced_works=["https://openalex.org/W654321", "https://openalex.org/W999999"],
        )
        db.add_all((cited, citing))
        db.commit()
        cited_id = cited.id
        citing_id = citing.id

    response = client.get("/api/v1/papers/graph")
    assert response.status_code == 200, response.text
    network = response.json()["citation_network"]
    assert network["node_count"] == 2
    assert network["edge_count"] == 1
    assert network["edges"][0]["source"] == f"paper-{citing_id}"
    assert network["edges"][0]["target"] == f"paper-{cited_id}"
