import hashlib
import hmac
import time

from fastapi import HTTPException, Request
from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.identity import LoginAttemptBucket
from app.services.auth_service import normalize_email

LOGIN_RATE_WINDOW_SECONDS = 900
LOGIN_RATE_LIMITS = {
    "ip": 100,
    "email": 20,
    "ip_email": 5,
}
REGISTRATION_RATE_LIMITS = {
    "registration_ip": 20,
    "registration_email": 5,
    "registration_ip_email": 3,
}


def _now() -> int:
    return int(time.time())


def _key_hash(scope: str, value: str) -> str:
    message = f"{scope}\0{value}".encode("utf-8")
    return hmac.new(
        settings.AUTH_SECRET_KEY.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


def _reserve_attempts(
    db: Session,
    buckets: tuple[tuple[str, str], ...],
    limits: dict[str, int],
    detail: str,
) -> None:
    now = _now()
    cutoff = now - LOGIN_RATE_WINDOW_SECONDS

    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        insert = sqlite_insert
    elif dialect == "postgresql":
        insert = postgres_insert
    else:
        raise RuntimeError(f"Login rate limiting does not support {dialect!r} databases.")

    db.execute(
        delete(LoginAttemptBucket).where(
            LoginAttemptBucket.window_started_at <= now - 2 * LOGIN_RATE_WINDOW_SECONDS
        )
    )
    retry_after = 0
    for scope, value in buckets:
        key_hash = _key_hash(scope, value)
        statement = (
            insert(LoginAttemptBucket)
            .values(
                key_hash=key_hash,
                window_started_at=now,
                attempt_count=1,
            )
            .on_conflict_do_update(
                index_elements=[LoginAttemptBucket.key_hash],
                set_={
                    "window_started_at": case(
                        (LoginAttemptBucket.window_started_at <= cutoff, now),
                        else_=LoginAttemptBucket.window_started_at,
                    ),
                    "attempt_count": case(
                        (LoginAttemptBucket.window_started_at <= cutoff, 1),
                        else_=LoginAttemptBucket.attempt_count + 1,
                    ),
                },
            )
            .returning(
                LoginAttemptBucket.attempt_count,
                LoginAttemptBucket.window_started_at,
            )
        )
        attempt_count, window_started_at = db.execute(statement).one()
        if attempt_count > limits[scope]:
            retry_after = max(
                retry_after,
                window_started_at + LOGIN_RATE_WINDOW_SECONDS - now,
            )

    db.commit()
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail=detail,
            headers={"Retry-After": str(retry_after)},
        )


def reserve_login_attempt(db: Session, request: Request, email: str) -> None:
    client_ip = request.client.host if request.client is not None else "unknown"
    normalized_email = normalize_email(email)
    _reserve_attempts(
        db,
        (
            ("ip", client_ip),
            ("email", normalized_email),
            ("ip_email", f"{client_ip}\0{normalized_email}"),
        ),
        LOGIN_RATE_LIMITS,
        "Too many sign-in attempts. Try again later.",
    )


def reserve_registration_attempt(db: Session, request: Request, email: str) -> None:
    client_ip = request.client.host if request.client is not None else "unknown"
    normalized_email = normalize_email(email)
    _reserve_attempts(
        db,
        (
            ("registration_ip", client_ip),
            ("registration_email", normalized_email),
            ("registration_ip_email", f"{client_ip}\0{normalized_email}"),
        ),
        REGISTRATION_RATE_LIMITS,
        "Too many registration attempts. Try again later.",
    )


def clear_account_login_attempts(db: Session, request: Request, email: str) -> None:
    client_ip = request.client.host if request.client is not None else "unknown"
    normalized_email = normalize_email(email)
    account_keys = (
        _key_hash("email", normalized_email),
        _key_hash("ip_email", f"{client_ip}\0{normalized_email}"),
    )
    db.execute(
        delete(LoginAttemptBucket).where(LoginAttemptBucket.key_hash.in_(account_keys))
    )
    db.commit()
