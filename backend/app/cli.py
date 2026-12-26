import argparse
from getpass import getpass
import re

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from app.db.migrations import migrate_database
from app.db.session import SessionLocal
from app.models.identity import Tenant, TenantMembership, User
from app.services.auth_service import create_password_hash, normalize_email


def bootstrap_admin(args: argparse.Namespace) -> None:
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?", args.tenant_slug):
        raise SystemExit("Workspace slug must contain 1-80 lowercase letters, digits, or hyphens.")
    try:
        email = normalize_email(str(TypeAdapter(EmailStr).validate_python(args.email)))
    except ValueError as exc:
        raise SystemExit("Enter a valid email address.") from exc

    password = getpass("Admin password (minimum 12 characters): ")
    confirmation = getpass("Confirm admin password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    try:
        password_digest = create_password_hash(password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    migrate_database()
    db = SessionLocal()
    try:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == args.tenant_slug))
        if tenant is None:
            tenant = Tenant(name=args.tenant_name, slug=args.tenant_slug)
            db.add(tenant)
            db.flush()
        if db.scalar(
            select(TenantMembership.id).where(TenantMembership.tenant_id == tenant.id)
        ) is not None:
            raise SystemExit(
                "This workspace already has members. Bootstrap only an empty workspace."
            )

        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, password_hash=password_digest, is_active=True)
            db.add(user)
            db.flush()
        elif not user.is_active:
            raise SystemExit("The existing account is disabled and cannot be bootstrapped.")

        db.add(TenantMembership(
            tenant_id=tenant.id,
            user_id=user.id,
            role="admin",
        ))
        db.commit()
        print(f"Created tenant administrator {email} for workspace '{tenant.slug}'.")
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="ResearchGraph AI administration tools.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    bootstrap = subparsers.add_parser(
        "bootstrap-admin",
        help="Create the first administrator in an empty workspace.",
    )
    bootstrap.add_argument("--tenant-name", default="Default Workspace")
    bootstrap.add_argument("--tenant-slug", default="default")
    bootstrap.add_argument("--email", required=True)
    args = parser.parse_args()

    if args.command == "bootstrap-admin":
        bootstrap_admin(args)


if __name__ == "__main__":
    main()
