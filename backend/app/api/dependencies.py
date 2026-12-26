from dataclasses import dataclass
from datetime import datetime, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.identity import AuthSession, TenantMembership, User

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    user_id: int
    tenant_id: int
    tenant_slug: str
    role: str
    session_id: str
    email: str


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Authentication is required or the session has expired.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.AUTH_SECRET_KEY,
            algorithms=["HS256"],
            issuer=settings.AUTH_TOKEN_ISSUER,
            options={"require": ["sub", "tid", "sid", "exp", "iat", "iss"]},
        )
        user_id = int(claims["sub"])
        tenant_id = int(claims["tid"])
        session_id = str(claims["sid"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise _unauthorized() from None

    session = db.get(AuthSession, session_id)
    user = db.get(User, user_id)
    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.user_id == user_id,
            TenantMembership.tenant_id == tenant_id,
        )
    )
    expires_at = session.expires_at if session is not None else None
    if expires_at is not None:
        expires_at = (
            expires_at.replace(tzinfo=timezone.utc)
            if expires_at.tzinfo is None
            else expires_at.astimezone(timezone.utc)
        )
    if (
        session is None
        or session.user_id != user_id
        or session.tenant_id != tenant_id
        or session.revoked_at is not None
        or expires_at is None
        or expires_at <= datetime.now(timezone.utc)
        or user is None
        or not user.is_active
        or membership is None
    ):
        raise _unauthorized()

    return Principal(
        user_id=user.id,
        tenant_id=tenant_id,
        tenant_slug=claims.get("ts", ""),
        role=membership.role,
        session_id=session_id,
        email=user.email,
    )


def require_tenant_admin(
    principal: Principal = Depends(get_current_principal),
) -> Principal:
    if principal.role != "admin":
        raise HTTPException(status_code=403, detail="Tenant administrator privileges are required.")
    return principal
