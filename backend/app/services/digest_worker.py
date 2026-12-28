import logging
import smtplib
import ssl
import time
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from email.message import EmailMessage

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.migrations import migrate_database
from app.db.session import SessionLocal
from app.models.identity import Tenant, TenantMembership, User
from app.models.weekly_digest import WeeklyDigest
from app.services.source_service import InvalidSourceRecord, recommend_recent_papers

logger = logging.getLogger(__name__)
DIGEST_SEND_HOUR_UTC = 9


def _current_week_start(now: datetime) -> date:
    return now.date() - timedelta(days=now.weekday())


def _due_week_start(now: datetime) -> date | None:
    current_time = now
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    current_time = current_time.astimezone(timezone.utc)
    week_start = _current_week_start(current_time)
    scheduled_time = datetime.combine(
        week_start,
        datetime_time(hour=DIGEST_SEND_HOUR_UTC, tzinfo=timezone.utc),
    )
    return week_start if current_time >= scheduled_time else None


def _smtp_configuration_error() -> str | None:
    if not settings.SMTP_HOST.strip() or not settings.SMTP_FROM_EMAIL.strip():
        return "SMTP_HOST and SMTP_FROM_EMAIL must be configured."
    if bool(settings.SMTP_USERNAME) != bool(settings.SMTP_PASSWORD):
        return "SMTP_USERNAME and SMTP_PASSWORD must be configured together."
    return None


def _email_message(digest: WeeklyDigest, recipient: str) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = f"ResearchGraph weekly digest · {digest.week_start.isoformat()}"
    message["From"] = settings.SMTP_FROM_EMAIL
    message["To"] = recipient
    lines = [
        f"Your ResearchGraph recommendations for the week of {digest.week_start.isoformat()}",
        "",
    ]
    if digest.theme:
        lines.extend((f"Research themes: {digest.theme}", ""))
    if not digest.recommendations:
        lines.append("No new recommendations were returned this week.")
    for index, recommendation in enumerate(digest.recommendations, start=1):
        lines.extend((
            f"{index}. {recommendation['title']}",
            f"   Why this paper: {recommendation['why']}",
            f"   Citations: {recommendation['cited_by_count']}",
        ))
        if recommendation.get("landing_url"):
            lines.append(f"   Read more: {recommendation['landing_url']}")
        lines.append("")
    message.set_content("\n".join(lines))
    return message


def _deliver_digest_email(db: Session, digest: WeeklyDigest) -> None:
    if digest.email_status == "sent":
        return
    config_error = _smtp_configuration_error()
    if config_error:
        if digest.email_status != "not_configured":
            digest.email_status = "not_configured"
            db.commit()
            logger.warning(
                "Weekly digest %s email is not configured: %s",
                digest.id,
                config_error,
            )
        return

    recipients = db.execute(
        select(User.id, User.email)
        .join(TenantMembership, TenantMembership.user_id == User.id)
        .where(
            TenantMembership.tenant_id == digest.tenant_id,
            User.is_active.is_(True),
        )
        .order_by(User.id)
    ).all()
    if not recipients:
        if digest.email_status != "no_recipients":
            digest.email_status = "no_recipients"
            db.commit()
        return

    now = datetime.now(timezone.utc)
    last_attempt = digest.email_last_attempt_at
    if last_attempt is not None:
        if last_attempt.tzinfo is None:
            last_attempt = last_attempt.replace(tzinfo=timezone.utc)
        if now - last_attempt < timedelta(hours=1):
            return

    sent_user_ids = set(digest.email_sent_user_ids)
    digest.email_status = "pending"
    digest.email_last_attempt_at = now
    db.commit()
    try:
        with smtplib.SMTP(
            settings.SMTP_HOST,
            settings.SMTP_PORT,
            timeout=20,
        ) as client:
            if settings.SMTP_USE_STARTTLS:
                client.starttls(context=ssl.create_default_context())
            if settings.SMTP_USERNAME:
                client.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            for user_id, email in recipients:
                if user_id in sent_user_ids:
                    continue
                refused = client.send_message(_email_message(digest, email))
                if refused:
                    raise smtplib.SMTPRecipientsRefused(refused)
                sent_user_ids.add(user_id)
                digest.email_sent_user_ids = sorted(sent_user_ids)
                db.commit()
    except (OSError, RuntimeError, smtplib.SMTPException, ssl.SSLError):
        digest.email_status = "failed"
        db.commit()
        logger.exception("Email delivery failed for weekly digest %s.", digest.id)
        return

    digest.email_status = "sent"
    db.commit()


def process_tenant_weekly_digest(
    db: Session,
    tenant_id: int,
    week_start: date,
) -> WeeklyDigest:
    digest = db.scalar(
        select(WeeklyDigest).where(
            WeeklyDigest.tenant_id == tenant_id,
            WeeklyDigest.week_start == week_start,
        )
    )
    if digest is None:
        recommendations = recommend_recent_papers(
            db,
            tenant_id,
            days=7,
            limit=12,
        )
        digest = WeeklyDigest(
            tenant_id=tenant_id,
            week_start=week_start,
            theme=recommendations.theme,
            recommendations=[
                item.model_dump(mode="json")
                for item in recommendations.results
            ],
            email_status="pending",
        )
        db.add(digest)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            digest = db.scalar(
                select(WeeklyDigest).where(
                    WeeklyDigest.tenant_id == tenant_id,
                    WeeklyDigest.week_start == week_start,
                )
            )
            if digest is None:
                raise
        db.refresh(digest)

    _deliver_digest_email(db, digest)
    return digest


def run_weekly_digest_cycle(now: datetime | None = None) -> None:
    week_start = _due_week_start(now or datetime.now(timezone.utc))
    if week_start is None:
        return

    db = SessionLocal()
    try:
        tenant_ids = db.scalars(select(Tenant.id).order_by(Tenant.id)).all()
        for tenant_id in tenant_ids:
            try:
                process_tenant_weekly_digest(db, tenant_id, week_start)
            except (HTTPException, InvalidSourceRecord, SQLAlchemyError):
                db.rollback()
                logger.exception(
                    "Weekly digest generation failed for tenant %s.",
                    tenant_id,
                )
    finally:
        db.close()


def main() -> None:
    migrate_database()
    logger.info("Weekly digest worker started; schedule is Monday at 09:00 UTC.")
    while True:
        run_weekly_digest_cycle()
        time.sleep(settings.DIGEST_POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
