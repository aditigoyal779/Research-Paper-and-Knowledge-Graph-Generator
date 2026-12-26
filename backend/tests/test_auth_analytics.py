from fastapi.testclient import TestClient

from app.main import app
from app.models.identity import Tenant, TenantMembership, User
from app.models.paper import Paper
from app.services.auth_service import create_password_hash, issue_session
from app.services.graph_service import KnowledgeGraphBuilder


def test_authentication_rotates_refresh_tokens_and_revokes_sessions(tenant_test_context):
    client, _, _ = tenant_test_context
    client.headers.pop("Authorization")

    missing_auth = client.get("/api/v1/papers")
    assert missing_auth.status_code == 401

    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "ADMIN@example.com",
            "password": "test-password-123",
            "tenant_slug": "test-workspace",
        },
    )
    assert login.status_code == 200, login.text
    original_refresh = login.json()["refresh_token"]

    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": original_refresh},
    )
    assert refreshed.status_code == 200
    replacement_refresh = refreshed.json()["refresh_token"]
    assert replacement_refresh != original_refresh
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": original_refresh},
    ).status_code == 401

    client.headers.update({
        "Authorization": f"Bearer {refreshed.json()['access_token']}"
    })
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_workspace_admin_can_create_a_member(tenant_test_context):
    client, _, _ = tenant_test_context
    created = client.post(
        "/api/v1/auth/users",
        json={
            "email": "researcher@example.com",
            "password": "member-password-789",
            "role": "member",
        },
    )
    assert created.status_code == 201
    assert created.json()["role"] == "member"
    assert created.json()["tenant_name"] == "Test Workspace"

    duplicate = client.post(
        "/api/v1/auth/users",
        json={
            "email": "RESEARCHER@example.com",
            "password": "member-password-789",
            "role": "member",
        },
    )
    assert duplicate.status_code == 409


def test_papers_and_graphs_are_isolated_by_tenant(tenant_test_context):
    client, test_sessions, tenant_id = tenant_test_context
    with test_sessions() as db:
        other_tenant = Tenant(name="Other Workspace", slug="other-workspace")
        other_user = User(
            email="other@example.com",
            password_hash=create_password_hash("another-password-456"),
            is_active=True,
        )
        db.add_all((other_tenant, other_user))
        db.flush()
        membership = TenantMembership(
            user_id=other_user.id,
            tenant_id=other_tenant.id,
            role="admin",
        )
        db.add(membership)
        db.flush()
        tokens = issue_session(db, other_user, other_tenant, membership)

        own_paper = Paper(
            tenant_id=tenant_id,
            title="Tenant One",
            filename="one.pdf",
            sha256="1" * 64,
            storage_path="one.pdf",
            extracted_text="[PAGE 1] We use the Cora dataset and report accuracy.",
        )
        other_paper = Paper(
            tenant_id=other_tenant.id,
            title="Tenant Two",
            filename="two.pdf",
            sha256="2" * 64,
            storage_path="two.pdf",
            extracted_text="[PAGE 1] We use the PrivateCorpus dataset and report recall.",
        )
        db.add_all((own_paper, other_paper))
        db.flush()
        other_paper_id = other_paper.id
        own_paper_id = own_paper.id
        KnowledgeGraphBuilder(db, own_paper).build()
        KnowledgeGraphBuilder(db, other_paper).build()
        db.commit()

    papers = client.get("/api/v1/papers")
    assert papers.status_code == 200
    assert [paper["id"] for paper in papers.json()] == [own_paper_id]
    assert client.get(f"/api/v1/papers/{other_paper_id}").status_code == 404
    corpus_graph = client.get("/api/v1/papers/graph")
    assert corpus_graph.status_code == 200
    assert not any(
        node["name"] == "PrivateCorpus"
        for node in corpus_graph.json()["nodes"]
    )

    other_client = TestClient(app)
    other_client.headers.update({
        "Authorization": f"Bearer {tokens['access_token']}"
    })
    assert [
        paper["id"] for paper in other_client.get("/api/v1/papers").json()
    ] == [other_paper_id]


def test_analytics_compare_and_recurring_gaps_include_page_evidence(tenant_test_context):
    client, test_sessions, tenant_id = tenant_test_context
    text = (
        "[PAGE 1]\nThis paper aims to evaluate graph retrieval. "
        "More research is needed to confirm generalization."
    )
    with test_sessions() as db:
        papers = [
            Paper(
                tenant_id=tenant_id,
                title=f"Study {index}",
                filename=f"study-{index}.pdf",
                sha256=f"{index:064x}",
                storage_path=f"study-{index}.pdf",
                extracted_text=text,
            )
            for index in (1, 2)
        ]
        db.add_all(papers)
        db.commit()
        paper_ids = [paper.id for paper in papers]

    overview = client.get("/api/v1/analytics/overview?days=7")
    assert overview.status_code == 200
    assert overview.json()["total_papers"] == 2
    assert len(overview.json()["upload_trend"]) == 7

    comparison = client.post(
        "/api/v1/analytics/compare",
        json={"paper_ids": paper_ids},
    )
    assert comparison.status_code == 200
    assert [paper["paper_id"] for paper in comparison.json()["papers"]] == paper_ids
    assert comparison.json()["papers"][0]["research_objectives"]

    candidates = client.get("/api/v1/analytics/research-gaps?min_papers=2")
    assert candidates.status_code == 200
    candidate = next(
        item for item in candidates.json()
        if item["supporting_papers"] == 2
    )
    assert all(item["page"] == 1 for item in candidate["evidence"])
    assert "not proof" in candidate["interpretation"]


def test_comparison_cannot_include_another_tenant_paper(tenant_test_context):
    client, test_sessions, tenant_id = tenant_test_context
    with test_sessions() as db:
        other_tenant = Tenant(name="Separate", slug="separate")
        db.add(other_tenant)
        db.flush()
        papers = [
            Paper(
                tenant_id=tenant_id,
                title="Visible",
                filename="visible.pdf",
                sha256="3" * 64,
                storage_path="visible.pdf",
                extracted_text="[PAGE 1] Study aims to evaluate retrieval.",
            ),
            Paper(
                tenant_id=other_tenant.id,
                title="Private",
                filename="private.pdf",
                sha256="4" * 64,
                storage_path="private.pdf",
                extracted_text="[PAGE 1] Study aims to evaluate retrieval.",
            ),
        ]
        db.add_all(papers)
        db.commit()
        paper_ids = [paper.id for paper in papers]

    response = client.post(
        "/api/v1/analytics/compare",
        json={"paper_ids": paper_ids},
    )
    assert response.status_code == 404
    assert "Private" not in response.text
