import argparse
import sys
from getpass import getpass

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User, UserRole
from app.schemas.auth import RegisterRequest


def create_initial_admin(db: Session, full_name: str, email: str, password: str) -> User:
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(1729382259)"))
    if db.query(User).filter(User.role == UserRole.ADMIN).first():
        raise ValueError("An administrator already exists; use the Administration screen to manage roles.")

    payload = RegisterRequest(full_name=full_name.strip(), email=email, password=password)
    normalized_email = str(payload.email).lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    if user is not None:
        if not user.is_active:
            raise ValueError("The existing account is disabled and cannot be promoted.")
        user.role = UserRole.ADMIN
        user.hashed_password = hash_password(payload.password)
    else:
        user = User(
            full_name=payload.full_name,
            email=normalized_email,
            hashed_password=hash_password(payload.password),
            role=UserRole.ADMIN,
        )
        db.add(user)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ValueError("Could not create the administrator account because the email is already in use.") from None
    db.refresh(user)
    return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AegisReview administrative commands")
    parser.add_argument("command", choices=["create-admin"])
    args = parser.parse_args(argv)
    if args.command != "create-admin":
        return 2

    full_name = input("Administrator full name: ").strip()
    email = input("Administrator email: ").strip()
    password = getpass("Administrator password (hidden): ")
    confirmation = getpass("Confirm password (hidden): ")
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        return 1

    try:
        with SessionLocal() as db:
            admin = create_initial_admin(db, full_name, email, password)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1

    print(f"Administrator account ready for {admin.email}. Sign in using the password you entered.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
