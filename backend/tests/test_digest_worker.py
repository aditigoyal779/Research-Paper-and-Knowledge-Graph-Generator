from datetime import date, datetime, timezone

from app.core.config import settings
from app.models.identity import Tenant
from app.models.weekly_digest import WeeklyDigest
from app.schemas.sources import PaperRecommendation, RecommendationResponse
from app.services.digest_worker import _due_week_start, process_tenant_weekly_digest


def _recommendations():
    return RecommendationResponse(
        days=7,
        theme="graph retrieval",
        results=[
            PaperRecommendation(
                source="openalex",
                source_id="W123456",
                title="Evidence-linked graph retrieval",
                relevance_score=0.9,
                why="Matches graph retrieval in the workspace.",
                landing_url="https://openalex.org/W123456",
            ),
        ],
    )


def test_digest_schedule_starts_monday_at_0900_utc():
    assert _due_week_start(datetime(2026, 12, 28, 8, 59, tzinfo=timezone.utc)) is None
    assert _due_week_start(datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)) == date(2026, 12, 28)


def test_weekly_digest_is_persisted_and_visible_in_app(
    tenant_test_context,
    monkeypatch,
):
    client, test_sessions, tenant_id = tenant_test_context
    monkeypatch.setattr(
        "app.services.digest_worker.recommend_recent_papers",
        lambda *args, **kwargs: _recommendations(),
    )
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "")

    with test_sessions() as db:
        digest = process_tenant_weekly_digest(db, tenant_id, date(2026, 12, 21))
        assert digest.email_status == "not_configured"

    response = client.get("/api/v1/sources/digests/latest")

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["week_start"] == "2026-12-21"
    assert payload["email_status"] == "not_configured"
    assert payload["results"][0]["title"] == "Evidence-linked graph retrieval"


def test_weekly_digest_sends_individual_email_only_once(
    tenant_test_context,
    monkeypatch,
):
    _, test_sessions, tenant_id = tenant_test_context
    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            assert host == "mail.example.test"
            assert port == 587
            assert timeout == 20

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def starttls(self, context):
            assert context is not None

        def send_message(self, message):
            sent_messages.append(message)
            return {}

    monkeypatch.setattr(settings, "SMTP_HOST", "mail.example.test")
    monkeypatch.setattr(settings, "SMTP_FROM_EMAIL", "digest@example.test")
    monkeypatch.setattr(settings, "SMTP_USE_STARTTLS", True)
    monkeypatch.setattr("app.services.digest_worker.smtplib.SMTP", FakeSMTP)
    monkeypatch.setattr(
        "app.services.digest_worker.recommend_recent_papers",
        lambda *args, **kwargs: _recommendations(),
    )

    with test_sessions() as db:
        first = process_tenant_weekly_digest(db, tenant_id, date(2026, 12, 21))
        second = process_tenant_weekly_digest(db, tenant_id, date(2026, 12, 21))

    assert first.email_status == second.email_status == "sent"
    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "admin@example.com"
    assert "Evidence-linked graph retrieval" in sent_messages[0].get_content()
    assert first.email_sent_user_ids == [1]


def test_latest_digest_does_not_cross_workspace_boundaries(tenant_test_context):
    client, test_sessions, _ = tenant_test_context
    with test_sessions() as db:
        other_tenant = Tenant(name="Other Workspace", slug="other-workspace")
        db.add(other_tenant)
        db.flush()
        db.add(WeeklyDigest(
            tenant_id=other_tenant.id,
            week_start=date(2026, 12, 21),
            recommendations=[],
            email_status="sent",
        ))
        db.commit()

    response = client.get("/api/v1/sources/digests/latest")

    assert response.status_code == 200
    assert response.json() is None
