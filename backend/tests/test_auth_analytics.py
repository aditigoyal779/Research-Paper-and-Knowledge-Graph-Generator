from fastapi.testclient import TestClient
import jwt
from sqlalchemy import select

from app.core.config import settings
from app.main import app
from app.models.identity import AuthSession, Tenant, TenantMembership, User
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


def test_public_registration_creates_a_private_admin_workspace_and_allows_login(
    tenant_test_context,
):
    client, test_sessions, _ = tenant_test_context
    client.headers.pop("Authorization")
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "New.Researcher@example.com",
            "password": "research-password-456",
            "workspace_name": "My New Research Team",
        },
    )
    assert response.status_code == 201, response.text
    profile = response.json()
    assert profile["email"] == "new.researcher@example.com"
    assert profile["tenant_name"] == "My New Research Team"
    assert profile["tenant_slug"].startswith("my-new-research-team-")
    assert profile["role"] == "admin"

    with test_sessions() as db:
        assert db.scalar(select(Tenant.id).where(Tenant.slug == profile["tenant_slug"]))
        assert db.scalar(
            select(TenantMembership.id).where(
                TenantMembership.tenant_id == profile["tenant_id"],
                TenantMembership.role == "admin",
            )
        )

    login = client.post(
        "/api/v1/auth/session/login",
        headers={"Origin": "http://localhost:3000"},
        json={
            "email": "new.researcher@example.com",
            "password": "research-password-456",
        },
    )
    assert login.status_code == 200, login.text
    assert login.json()["user"]["tenant_id"] == profile["tenant_id"]
    assert "httponly" in login.headers["set-cookie"].lower()


def test_registration_rejects_duplicate_email_and_blank_workspace(
    tenant_test_context,
):
    client, _, _ = tenant_test_context
    duplicate = client.post(
        "/api/v1/auth/register",
        json={
            "email": "ADMIN@example.com",
            "password": "another-password-456",
            "workspace_name": "Another Workspace",
        },
    )
    assert duplicate.status_code == 409
    assert "already have an account" in duplicate.json()["detail"]

    blank_workspace = client.post(
        "/api/v1/auth/register",
        json={
            "email": "valid@example.com",
            "password": "another-password-456",
            "workspace_name": "   ",
        },
    )
    assert blank_workspace.status_code == 422


def test_registration_attempts_are_rate_limited(tenant_test_context, monkeypatch):
    from app.services import auth_rate_limit

    client, _, _ = tenant_test_context
    monkeypatch.setattr(
        auth_rate_limit,
        "REGISTRATION_RATE_LIMITS",
        {
            "registration_ip": 1,
            "registration_email": 1,
            "registration_ip_email": 1,
        },
    )
    now = [1_900_000_000]
    monkeypatch.setattr(auth_rate_limit, "_now", lambda: now[0])
    registration = {
        "email": "new@example.com",
        "password": "research-password-456",
        "workspace_name": "New Workspace",
    }

    assert client.post("/api/v1/auth/register", json=registration).status_code == 201
    limited = client.post(
        "/api/v1/auth/register",
        json={**registration, "email": "another@example.com"},
    )
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0


def test_user_can_change_password_and_all_existing_sessions_are_revoked(
    tenant_test_context,
):
    client, test_sessions, tenant_id = tenant_test_context
    access_token = client.headers["Authorization"].split(" ", 1)[1]
    current_session_id = jwt.decode(
        access_token,
        options={"verify_signature": False, "verify_exp": False},
    )["sid"]
    with test_sessions() as db:
        user = db.scalar(select(User).where(User.email == "admin@example.com"))
        tenant = db.get(Tenant, tenant_id)
        membership = db.scalar(
            select(TenantMembership).where(
                TenantMembership.user_id == user.id,
                TenantMembership.tenant_id == tenant_id,
            )
        )
        issue_session(db, user, tenant, membership)
        db.commit()
        old_session_ids = db.scalars(
            select(AuthSession.id).where(AuthSession.user_id == user.id)
        ).all()

    wrong_current_password = client.post(
        "/api/v1/auth/password/change",
        json={
            "current_password": "incorrect-password",
            "new_password": "new-password-456",
        },
    )
    assert wrong_current_password.status_code == 403

    short_password = client.post(
        "/api/v1/auth/password/change",
        json={
            "current_password": "test-password-123",
            "new_password": "too-short",
        },
    )
    assert short_password.status_code == 422

    changed = client.post(
        "/api/v1/auth/password/change",
        json={
            "current_password": "test-password-123",
            "new_password": "new-password-456",
        },
    )
    assert changed.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 200

    with test_sessions() as db:
        revoked = db.scalars(
            select(AuthSession).where(AuthSession.id.in_(old_session_ids))
        ).all()
        assert len(revoked) == 2
        assert all(
            (session.revoked_at is None) == (session.id == current_session_id)
            for session in revoked
        )

    assert client.post(
        "/api/v1/auth/login",
        json={
            "email": "admin@example.com",
            "password": "test-password-123",
            "tenant_slug": "test-workspace",
        },
    ).status_code == 401
    assert client.post(
        "/api/v1/auth/login",
        json={
            "email": "admin@example.com",
            "password": "new-password-456",
            "tenant_slug": "test-workspace",
        },
    ).status_code == 200


def test_login_attempts_are_limited_and_account_limit_resets_after_window(
    tenant_test_context,
    monkeypatch,
):
    from app.services import auth_rate_limit

    client, _, _ = tenant_test_context
    client.headers.pop("Authorization")
    monkeypatch.setattr(
        auth_rate_limit,
        "LOGIN_RATE_LIMITS",
        {"ip": 3, "email": 3, "ip_email": 2},
    )
    now = [1_900_000_000]
    monkeypatch.setattr(auth_rate_limit, "_now", lambda: now[0])
    bad_credentials = {
        "email": "admin@example.com",
        "password": "wrong-password-123",
        "tenant_slug": "test-workspace",
    }

    assert client.post("/api/v1/auth/login", json=bad_credentials).status_code == 401
    assert client.post("/api/v1/auth/login", json=bad_credentials).status_code == 401
    limited = client.post("/api/v1/auth/login", json=bad_credentials)
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0

    now[0] += auth_rate_limit.LOGIN_RATE_WINDOW_SECONDS + 1
    recovered = client.post(
        "/api/v1/auth/login",
        json={
            **bad_credentials,
            "password": "test-password-123",
        },
    )
    assert recovered.status_code == 200


def test_browser_session_uses_http_only_refresh_cookie(tenant_test_context, monkeypatch):
    client, _, _ = tenant_test_context
    client.headers.pop("Authorization")
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "CORS_ORIGINS", "http://localhost:3000")
    headers = {"Origin": "http://localhost:3000"}
    credentials = {
        "email": "admin@example.com",
        "password": "test-password-123",
        "tenant_slug": "test-workspace",
    }

    login = client.post(
        "/api/v1/auth/session/login",
        json=credentials,
        headers=headers,
    )
    assert login.status_code == 200
    assert "refresh_token" not in login.json()
    assert "httponly" in login.headers["set-cookie"].lower()
    assert "samesite=strict" in login.headers["set-cookie"].lower()
    assert "path=/api/v1/auth/session" in login.headers["set-cookie"].lower()
    original_cookie = login.cookies.get("researchgraph_refresh")
    assert original_cookie

    refreshed = client.post(
        "/api/v1/auth/session/refresh",
        headers=headers,
    )
    assert refreshed.status_code == 200
    assert "refresh_token" not in refreshed.json()
    assert refreshed.cookies.get("researchgraph_refresh") != original_cookie

    logout = client.post("/api/v1/auth/session/logout", headers=headers)
    assert logout.status_code == 204
    assert "max-age=0" in logout.headers["set-cookie"].lower()
    assert client.post("/api/v1/auth/session/refresh", headers=headers).status_code == 401


def test_browser_session_rejects_untrusted_origins_and_secures_production_cookie(
    tenant_test_context,
    monkeypatch,
):
    client, _, _ = tenant_test_context
    client.headers.pop("Authorization")
    credentials = {
        "email": "admin@example.com",
        "password": "test-password-123",
        "tenant_slug": "test-workspace",
    }
    monkeypatch.setattr(settings, "CORS_ORIGINS", "http://localhost:3000")
    rejected = client.post(
        "/api/v1/auth/session/login",
        json=credentials,
        headers={"Origin": "https://untrusted.example"},
    )
    assert rejected.status_code == 403

    monkeypatch.setattr(settings, "APP_ENV", "production")
    login = client.post(
        "/api/v1/auth/session/login",
        json=credentials,
        headers={"Origin": "http://localhost:3000"},
    )
    assert login.status_code == 200
    assert "secure" in login.headers["set-cookie"].lower()


def test_browser_logout_revokes_valid_access_session_without_cookie(tenant_test_context):
    client, _, _ = tenant_test_context
    response = client.post(
        "/api/v1/auth/session/logout",
        headers={"Origin": "http://localhost:3000"},
    )
    assert response.status_code == 204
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
        "The problem is that prior systems omit relevant passages. "
        "We use a transformer on the MedNLI dataset and report accuracy. "
        "Our main contribution is a page-aware evidence framework. "
        "We find that retrieval improves with passage evidence. "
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
    compared_paper = comparison.json()["papers"][0]
    assert compared_paper["research_objectives"]
    assert compared_paper["research_problems"]
    assert compared_paper["research_findings"]
    assert compared_paper["research_gaps"]
    assert compared_paper["limitations_and_future_work"]
    assert compared_paper["author_contributions"]
    assert compared_paper["algorithms_and_methods"]
    assert compared_paper["datasets"]
    assert compared_paper["evaluation_metrics"]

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


def test_analytics_filters_publication_metadata_and_reports_citation_counts(
    tenant_test_context,
):
    client, test_sessions, tenant_id = tenant_test_context
    with test_sessions() as db:
        db.add_all([
            Paper(
                tenant_id=tenant_id,
                title="Published article",
                source="openalex",
                source_id="W101",
                publication_year=2022,
                publication_type="article",
                cited_by_count=20,
                topics=["Graph retrieval"],
                status="metadata_only",
            ),
            Paper(
                tenant_id=tenant_id,
                title="Recent preprint",
                source="arxiv",
                source_id="2301.12345",
                publication_year=2024,
                publication_type="preprint",
                cited_by_count=7,
                topics=["Graph retrieval", "Question answering"],
                status="metadata_only",
            ),
            Paper(
                tenant_id=tenant_id,
                title="Unclassified upload",
                filename="upload.pdf",
                sha256="5" * 64,
                storage_path="upload.pdf",
            ),
        ])
        db.commit()

    response = client.get(
        "/api/v1/analytics/overview?year_from=2020&year_to=2023&publication_type=article"
    )
    assert response.status_code == 200, response.text
    overview = response.json()
    assert overview["total_papers"] == 1
    assert overview["total_citations"] == 20
    assert overview["publication_years"] == [{"year": 2022, "paper_count": 1}]
    assert overview["publication_types"] == [{"publication_type": "article", "paper_count": 1}]
    assert overview["source_counts"] == [{"source": "openalex", "paper_count": 1}]
    assert overview["filters"]["publication_type"] == "article"
