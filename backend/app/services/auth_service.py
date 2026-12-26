import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.identity import AuthSession, Tenant, TenantMembership, User

password_hash = PasswordHash.recommended()


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def create_password_hash(password: str) -> str:
    if len(password) < settings.AUTH_MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must contain at least {settings.AUTH_MIN_PASSWORD_LENGTH} characters."
        )
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        return password_hash.verify(password, hashed_password)
    except (HashVerificationError, UnknownHashError):
        return False


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _access_token(
    user: User,
    tenant: Tenant,
    membership: TenantMembership,
    session_id: str,
) -> str:
    issued_at = datetime.now(timezone.utc)
    expires_at = issued_at + timedelta(minutes=settings.AUTH_ACCESS_TOKEN_MINUTES)
    return jwt.encode(
        {
            "sub": str(user.id),
            "tid": tenant.id,
            "ts": tenant.slug,
            "role": membership.role,
            "sid": session_id,
            "iat": issued_at,
            "exp": expires_at,
            "iss": settings.AUTH_TOKEN_ISSUER,
        },
        settings.AUTH_SECRET_KEY,
        algorithm="HS256",
    )


def _profile(user: User, tenant: Tenant, membership: TenantMembership) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "tenant_id": tenant.id,
        "tenant_name": tenant.name,
        "tenant_slug": tenant.slug,
        "role": membership.role,
    }


def issue_session(
    db: Session,
    user: User,
    tenant: Tenant,
    membership: TenantMembership,
) -> dict[str, Any]:
    session_id = str(uuid4())
    refresh_token = secrets.token_urlsafe(48)
    now = datetime.now(timezone.utc)
    db.add(AuthSession(
        id=session_id,
        user_id=user.id,
        tenant_id=tenant.id,
        refresh_token_hash=hash_refresh_token(refresh_token),
        created_at=now,
        last_used_at=now,
        expires_at=now + timedelta(days=settings.AUTH_REFRESH_TOKEN_DAYS),
    ))
    return {
        "access_token": _access_token(user, tenant, membership, session_id),
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": settings.AUTH_ACCESS_TOKEN_MINUTES * 60,
        "user": _profile(user, tenant, membership),
    }


def issue_rotated_session(
    user: User,
    tenant: Tenant,
    membership: TenantMembership,
    session_id: str,
    refresh_token: str,
) -> dict[str, Any]:
    return {
        "access_token": _access_token(user, tenant, membership, session_id),
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": settings.AUTH_ACCESS_TOKEN_MINUTES * 60,
        "user": _profile(user, tenant, membership),
    }
