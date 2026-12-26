import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import Principal, get_current_principal, require_tenant_admin
from app.core.config import settings
from app.db.session import get_db
from app.models.identity import AuthSession, Tenant, TenantMembership, User
from app.schemas.auth import (
    CreateMemberRequest,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
    UserProfile,
)
from app.services.auth_service import (
    create_password_hash,
    hash_refresh_token,
    issue_rotated_session,
    issue_session,
    normalize_email,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


def _invalid_credentials() -> HTTPException:
    return HTTPException(status_code=401, detail="Invalid email, password, or workspace.")


def _is_expired(expires_at: datetime) -> bool:
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at <= datetime.now(timezone.utc)


def _get_membership(db: Session, user_id: int, tenant_id: int) -> TenantMembership | None:
    return db.scalar(
        select(TenantMembership).where(
            TenantMembership.user_id == user_id,
            TenantMembership.tenant_id == tenant_id,
        )
    )


@router.post("/login", response_model=TokenResponse)
def login(request: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(
        select(User).where(User.email == normalize_email(str(request.email)))
    )
    if user is None or not user.is_active or not verify_password(request.password, user.password_hash):
        raise _invalid_credentials()

    memberships = db.scalars(
        select(TenantMembership)
        .join(Tenant, Tenant.id == TenantMembership.tenant_id)
        .where(
            TenantMembership.user_id == user.id,
            *(
                [Tenant.slug == request.tenant_slug.strip().lower()]
                if request.tenant_slug
                else []
            ),
        )
        .order_by(Tenant.id)
    ).all()
    if not memberships:
        raise _invalid_credentials()
    if len(memberships) > 1 and not request.tenant_slug:
        raise HTTPException(
            status_code=409,
            detail="This account belongs to multiple workspaces; include tenant_slug.",
        )

    membership = memberships[0]
    tenant = db.get(Tenant, membership.tenant_id)
    if tenant is None:
        raise _invalid_credentials()

    result = issue_session(db, user, tenant, membership)
    db.commit()
    return result


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(request: RefreshRequest, db: Session = Depends(get_db)):
    previous_hash = hash_refresh_token(request.refresh_token)
    session = db.scalar(
        select(AuthSession).where(AuthSession.refresh_token_hash == previous_hash)
    )
    if (
        session is None
        or session.revoked_at is not None
        or _is_expired(session.expires_at)
    ):
        raise _invalid_credentials()

    user = db.get(User, session.user_id)
    tenant = db.get(Tenant, session.tenant_id)
    membership = _get_membership(db, session.user_id, session.tenant_id)
    if user is None or not user.is_active or tenant is None or membership is None:
        raise _invalid_credentials()

    now = datetime.now(timezone.utc)
    new_refresh_token = secrets.token_urlsafe(48)
    rotated = db.execute(
        update(AuthSession)
        .where(
            AuthSession.id == session.id,
            AuthSession.refresh_token_hash == previous_hash,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
        .values(
            refresh_token_hash=hash_refresh_token(new_refresh_token),
            last_used_at=now,
            expires_at=now + timedelta(days=settings.AUTH_REFRESH_TOKEN_DAYS),
        )
        .execution_options(synchronize_session=False)
    )
    if rotated.rowcount != 1:
        db.rollback()
        raise _invalid_credentials()
    result = issue_rotated_session(
        user,
        tenant,
        membership,
        session.id,
        new_refresh_token,
    )
    db.commit()
    return result


@router.post("/logout", status_code=204)
def logout(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    session = db.get(AuthSession, principal.session_id)
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()


@router.get("/me", response_model=UserProfile)
def current_user(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    user = db.get(User, principal.user_id)
    tenant = db.get(Tenant, principal.tenant_id)
    membership = _get_membership(db, principal.user_id, principal.tenant_id)
    if user is None or tenant is None or membership is None:
        raise _invalid_credentials()
    return {
        "id": user.id,
        "email": user.email,
        "tenant_id": tenant.id,
        "tenant_name": tenant.name,
        "tenant_slug": tenant.slug,
        "role": membership.role,
    }


@router.post("/users", response_model=UserProfile, status_code=201)
def create_tenant_user(
    request: CreateMemberRequest,
    principal: Principal = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    email = normalize_email(str(request.email))
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(status_code=409, detail="An account with that email already exists.")
    try:
        password_digest = create_password_hash(request.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    user = User(
        email=email,
        password_hash=password_digest,
        is_active=True,
    )
    db.add(user)
    db.flush()
    membership = TenantMembership(
        user_id=user.id,
        tenant_id=principal.tenant_id,
        role=request.role,
    )
    db.add(membership)
    tenant = db.get(Tenant, principal.tenant_id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="The user could not be added to this workspace.") from None
    return {
        "id": user.id,
        "email": user.email,
        "tenant_id": principal.tenant_id,
        "tenant_name": tenant.name if tenant else "Current workspace",
        "tenant_slug": principal.tenant_slug,
        "role": membership.role,
    }
