import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.session import Base, get_db
from app.main import app
import app.main as main
from app.models.identity import Tenant, TenantMembership, User
from app.services.auth_service import create_password_hash, issue_session


@pytest.fixture
def tenant_test_context(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text(
            "INSERT INTO alembic_version (version_num) VALUES ('0005_login_attempt_buckets')"
        ))
    test_sessions = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with test_sessions() as db:
        tenant = Tenant(name="Test Workspace", slug="test-workspace")
        user = User(
            email="admin@example.com",
            password_hash=create_password_hash("test-password-123"),
            is_active=True,
        )
        db.add_all((tenant, user))
        db.flush()
        membership = TenantMembership(
            user_id=user.id,
            tenant_id=tenant.id,
            role="admin",
        )
        db.add(membership)
        db.flush()
        tokens = issue_session(db, user, tenant, membership)
        tenant_id = tenant.id
        db.commit()

    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(settings, "GRAPH_BACKEND", "sqlite")
    monkeypatch.setattr(main, "migrate_database", lambda: None)
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {tokens['access_token']}"})
    try:
        yield client, test_sessions, tenant_id
    finally:
        client.close()
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(engine)
        engine.dispose()
