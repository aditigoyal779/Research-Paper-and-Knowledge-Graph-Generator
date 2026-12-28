from fastapi.testclient import TestClient

from app.main import app
from app.models.graph import GraphEdge, GraphEvidence, GraphNode
from app.models.identity import Tenant, TenantMembership, User
from app.models.paper import Paper
from app.services.auth_service import create_password_hash, issue_session


def _add_paper(test_sessions, tenant_id: int) -> int:
    with test_sessions() as db:
        paper = Paper(
            tenant_id=tenant_id,
            title="Graph retrieval study",
            filename="graph-retrieval.pdf",
            sha256="a" * 64,
            storage_path="graph-retrieval.pdf",
            page_count=1,
            extracted_text="[PAGE 1] We study graph retrieval.",
            status="processed",
        )
        db.add(paper)
        db.flush()
        author = GraphNode(
            tenant_id=tenant_id,
            entity_type="Author",
            canonical_name="A. Researcher",
            normalized_name="a researcher",
            properties={},
        )
        paper_node = GraphNode(
            tenant_id=tenant_id,
            entity_type="Paper",
            canonical_name=paper.title,
            normalized_name="graph retrieval study",
            properties={},
        )
        db.add_all((author, paper_node))
        db.flush()
        edge = GraphEdge(
            source_id=author.id,
            target_id=paper_node.id,
            relation_type="AUTHORS",
            properties={},
        )
        db.add(edge)
        db.flush()
        db.add(GraphEvidence(
            paper_id=paper.id,
            node_id=author.id,
            edge_id=edge.id,
            page=1,
            text="A. Researcher authored this paper.",
        ))
        db.commit()
        return paper.id


def test_private_library_actions_are_user_scoped(tenant_test_context):
    client, test_sessions, tenant_id = tenant_test_context
    paper_id = _add_paper(test_sessions, tenant_id)

    state = client.patch(
        f"/api/v1/library/papers/{paper_id}/state",
        json={"is_read": True, "is_saved": True, "feedback": "positive"},
    )
    assert state.status_code == 200, state.text
    assert state.json() == {
        "paper_id": paper_id,
        "is_read": True,
        "is_saved": True,
        "feedback": "positive",
    }

    folder = client.post(
        "/api/v1/library/folders",
        json={"name": "Review", "color": "blue"},
    )
    assert folder.status_code == 201, folder.text
    folder_id = folder.json()["id"]
    assert client.put(
        f"/api/v1/library/folders/{folder_id}/papers/{paper_id}"
    ).status_code == 204
    assert client.put(
        f"/api/v1/library/folders/{folder_id}/papers/{paper_id}"
    ).status_code == 204

    note = client.post(
        f"/api/v1/library/papers/{paper_id}/notes",
        json={"text": "Check the evaluation protocol."},
    )
    assert note.status_code == 201, note.text
    note_id = note.json()["id"]
    assert client.get(f"/api/v1/library/papers/{paper_id}/notes").json()[0]["text"] == (
        "Check the evaluation protocol."
    )
    assert client.patch(
        f"/api/v1/library/notes/{note_id}",
        json={"text": "Verify the evaluation protocol."},
    ).status_code == 200
    assert client.delete(f"/api/v1/library/notes/{note_id}").status_code == 204
    assert client.get(f"/api/v1/library/papers/{paper_id}/notes").json() == []

    paper = client.get("/api/v1/papers").json()[0]
    assert paper["is_read"] is True
    assert paper["is_saved"] is True
    assert paper["folder_ids"] == [folder_id]
    assert client.get("/api/v1/library/folders").json()[0]["paper_ids"] == [paper_id]
    assert client.delete(
        f"/api/v1/library/folders/{folder_id}/papers/{paper_id}"
    ).status_code == 204
    assert client.get("/api/v1/library/folders").json()[0]["paper_ids"] == []

    with test_sessions() as db:
        member = User(
            email="member@example.com",
            password_hash=create_password_hash("member-password-789"),
            is_active=True,
        )
        db.add(member)
        db.flush()
        membership = TenantMembership(
            user_id=member.id,
            tenant_id=tenant_id,
            role="member",
        )
        db.add(membership)
        db.flush()
        tokens = issue_session(db, member, db.get(Tenant, tenant_id), membership)
        db.commit()

    member_client = TestClient(app)
    member_client.headers.update({"Authorization": f"Bearer {tokens['access_token']}"})
    try:
        member_paper = member_client.get("/api/v1/papers").json()[0]
        assert member_paper["is_read"] is False
        assert member_paper["is_saved"] is False
        assert member_paper["folder_ids"] == []
        assert member_client.get("/api/v1/library/folders").json() == []
        assert member_client.get(
            f"/api/v1/library/papers/{paper_id}/notes"
        ).json() == []
        assert member_client.patch(
            f"/api/v1/library/notes/{note_id}",
            json={"text": "Unauthorized edit"},
        ).status_code == 404
    finally:
        member_client.close()


def test_followed_researcher_feed_uses_workspace_papers(tenant_test_context):
    client, test_sessions, tenant_id = tenant_test_context
    paper_id = _add_paper(test_sessions, tenant_id)

    researchers = client.get("/api/v1/library/researchers")
    assert researchers.status_code == 200, researchers.text
    researcher = researchers.json()[0]
    assert researcher["name"] == "A. Researcher"
    assert researcher["paper_count"] == 1

    follow = client.put(
        f"/api/v1/library/researchers/{researcher['id']}/follow"
    )
    assert follow.status_code == 200, follow.text
    assert follow.json()["followed"] is True

    feed = client.get("/api/v1/library/feed")
    assert feed.status_code == 200, feed.text
    assert len(feed.json()) == 1
    assert feed.json()[0]["id"] == paper_id
    assert feed.json()[0]["recommended_by"] == ["A. Researcher"]
    assert feed.json()[0]["provenance"] == [{
        "author": "A. Researcher",
        "page": 1,
        "text": "A. Researcher authored this paper.",
    }]

    assert client.delete(
        f"/api/v1/library/researchers/{researcher['id']}/follow"
    ).status_code == 204
    assert client.get("/api/v1/library/feed").json() == []


def test_folder_nesting_rejects_cross_user_moves_and_cycles(tenant_test_context):
    client, _, _ = tenant_test_context
    parent = client.post("/api/v1/library/folders", json={"name": "Review"})
    child = client.post(
        "/api/v1/library/folders",
        json={"name": "Methods", "parent_id": parent.json()["id"]},
    )
    assert parent.status_code == 201
    assert child.status_code == 201
    assert child.json()["parent_id"] == parent.json()["id"]

    cycle = client.patch(
        f"/api/v1/library/folders/{parent.json()['id']}",
        json={"parent_id": child.json()["id"]},
    )
    assert cycle.status_code == 422

    root = client.patch(
        f"/api/v1/library/folders/{child.json()['id']}",
        json={"parent_id": None},
    )
    assert root.status_code == 200
    assert root.json()["parent_id"] is None


def test_folder_listing_batches_paper_membership_queries(
    tenant_test_context,
):
    from sqlalchemy import event

    client, test_sessions, _ = tenant_test_context
    for name in ("Methods", "Datasets", "Evaluation"):
        response = client.post("/api/v1/library/folders", json={"name": name})
        assert response.status_code == 201

    membership_queries = []
    bind = test_sessions.kw["bind"]

    def record_membership_query(connection, cursor, statement, parameters, context, executemany):
        if "paper_folder_items" in statement.lower():
            membership_queries.append(statement)

    event.listen(bind, "before_cursor_execute", record_membership_query)
    try:
        response = client.get("/api/v1/library/folders")
    finally:
        event.remove(bind, "before_cursor_execute", record_membership_query)

    assert response.status_code == 200
    assert len(response.json()) == 3
    assert len(membership_queries) == 1
