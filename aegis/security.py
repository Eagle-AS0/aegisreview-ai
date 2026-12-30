"""Auth: password hashing, JWT issue/verify, FastAPI dependencies."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

import argon2
import bcrypt
from fastapi import Depends, Header, HTTPException, status
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from .config import settings
from .db import SessionLocal, User, UserRole, permissions_for_role

ALGORITHM = "HS256"

_argon = argon2.PasswordHasher(
    time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16
)


# --------------------------------------------------------------------------- #
# passwords
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    """Hash with Argon2id (OWASP baseline: t=3, m=64 MiB, p=4).

    Argon2id is memory-hard, which bcrypt is not — it is the current OWASP
    Password Storage recommendation. bcrypt hashes are still *verified*
    (``verify_password``) so pre-existing accounts keep working; they are
    transparently upgraded on successful sign-in (``needs_rehash``).
    """
    return _argon.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    if not hashed:
        return False
    if hashed.startswith(("argon2$", "$argon2")):
        try:
            return _argon.verify(hashed, password)
        except (argon2.exceptions.Argon2Error, ValueError, TypeError):
            return False
    # legacy bcrypt hashes ($2a$/$2b$/$2y$); bcrypt silently ignores bytes
    # past 72 — truncate explicitly so behaviour stays predictable.
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except (ValueError, TypeError):
        return False


def needs_rehash(hashed: str) -> bool:
    """True when ``hashed`` should be upgraded to the current Argon2id params.

    Covers both legacy bcrypt hashes and Argon2id hashes created with older
    (weaker) parameters. Calling this after a *successful* verification and
    rehashing gives transparent migration with no user-facing change.
    """
    if not hashed:
        return False
    if not hashed.startswith(("argon2$", "$argon2")):
        return True  # legacy bcrypt → upgrade
    try:
        return _argon.check_needs_rehash(hashed)
    except (ValueError, TypeError):
        return False


# --------------------------------------------------------------------------- #
# tokens
# --------------------------------------------------------------------------- #
def create_token(sub: str, kind: str, expires: timedelta, **claims: Any) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": sub, "type": kind, "iat": now, "exp": now + expires, **claims}
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def access_token(user: User) -> str:
    return create_token(
        user.id, "access", timedelta(minutes=settings.ACCESS_TOKEN_MINUTES),
        role=user.role.value, ep=user.session_epoch,
    )


def refresh_token(user: User) -> str:
    return create_token(user.id, "refresh", timedelta(days=settings.REFRESH_TOKEN_DAYS),
                        ep=user.session_epoch)


def _session_valid(user: User, payload: dict[str, Any]) -> bool:
    """Session-epoch check (§G active session management).

    A token carries the epoch it was issued at. Bumping ``user.session_epoch``
    (password change, password reset, logout-everywhere) instantly invalidates
    every token issued before it. Tokens without an epoch claim stay valid
    only while the epoch is still 0, so existing sessions survive the upgrade.
    """
    if "ep" in payload:
        return payload["ep"] == user.session_epoch
    return user.session_epoch == 0


def decode(token: str, expect: str = "access") -> dict[str, Any] | None:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except JWTError:
        return None
    if payload.get("type") != expect:
        return None
    return payload


# --------------------------------------------------------------------------- #
# dependencies
# --------------------------------------------------------------------------- #
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


Db = Annotated[Session, Depends(get_db)]

_CRED_ERROR = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _CRED_ERROR
    payload = decode(authorization.split(" ", 1)[1].strip())
    if not payload:
        raise _CRED_ERROR
    user = db.get(User, payload.get("sub", ""))
    if user is None or not user.is_active:
        raise _CRED_ERROR
    if not _session_valid(user, payload):
        raise _CRED_ERROR
    return user


def optional_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User | None:
    try:
        return current_user(authorization, db)
    except HTTPException:
        return None


def admin_user(user: User = Depends(current_user)) -> User:
    # ADMIN and SUPER_ADMIN may reach admin surfaces; SUPER_ADMIN additionally
    # passes the stricter SuperAdminUser gate below. The role is always read
    # from the database (current_user -> db.get), never trusted from the client.
    if user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return user


def super_admin_user(user: User = Depends(current_user)) -> User:
    """Strict gate: only the platform Super Admin passes."""
    if user.role != UserRole.SUPER_ADMIN:
        raise HTTPException(status_code=403, detail="Super admin privileges required")
    return user


def has_permission(user: User, permission: str) -> bool:
    """True when ``user`` holds ``permission``.

    The Super Admin holds every platform permission. Any other account holds
    exactly what ``db.ROLE_PERMISSIONS`` maps to its *stored database role* —
    never a role, claim or flag supplied by the browser.
    """
    if user.role == UserRole.SUPER_ADMIN:
        return True
    return permission in permissions_for_role(user.role.value)


def require_permission(permission: str):
    """Dependency factory: caller must hold ``permission`` (Super Admin always does).

    The permission set is resolved server-side from the authenticated user's row
    in the database (``current_user`` -> ``db.get(User, sub)``), so a tampered
    JWT role claim or a browser-supplied role cannot widen access.

    NOTE: a bare permission check is only appropriate where the permission itself
    implies platform-wide authority. Lower roles legitimately hold permissions
    such as ``scans.read`` or ``projects.manage`` for their *own* records, so any
    endpoint that exposes other tenants' data MUST additionally require the admin
    tier — use :func:`admin_permission` for every ``/api/admin/*`` route.

    Usage::

        def endpoint(_: User = require_permission("users.delete")): ...
    """

    def dep(user: User = Depends(current_user)) -> User:
        if has_permission(user, permission):
            return user
        raise HTTPException(
            status_code=403, detail=f"Missing permission: {permission}"
        )

    return Depends(dep)


def admin_permission(permission: str):
    """Admin-tier gate **and** permission check, for platform-wide admin routes.

    Both conditions are enforced server-side from the caller's database role:

    1. the account must be an ADMIN or SUPER_ADMIN, and
    2. its role must hold ``permission`` (the Super Admin holds all of them).

    This is the gate every ``/api/admin/*`` endpoint uses, so a developer or
    support account that holds a similarly-named permission for its own records
    can never reach another tenant's data.
    """

    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
            raise HTTPException(status_code=403, detail="Admin privileges required")
        if has_permission(user, permission):
            return user
        raise HTTPException(
            status_code=403, detail=f"Missing permission: {permission}"
        )

    return Depends(dep)


def support_user(user: User = Depends(current_user)) -> User:
    """Support staff (or any admin tier) — ticket handling per PDF DFD Level 1 Support."""
    if user.role not in (UserRole.SUPPORT, UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(status_code=403, detail="Support privileges required")
    return user


def staff_user(user: User = Depends(current_user)) -> User:
    """Support, Developer or an admin tier — the people who work tickets.

    A plain USER never passes this gate. Passing it still does **not** grant
    access to any user's AI API key: no such capability exists in the platform.
    """
    if user.role not in (
        UserRole.SUPPORT, UserRole.DEVELOPER, UserRole.ADMIN, UserRole.SUPER_ADMIN
    ):
        raise HTTPException(status_code=403, detail="Support staff privileges required")
    return user


def any_role(*roles: UserRole):
    """Dependency factory: current user must hold one of ``roles`` (admin tiers always allowed)."""

    def dep(user: User = Depends(current_user)) -> User:
        if user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN) or user.role in roles:
            return user
        raise HTTPException(status_code=403, detail="Insufficient role for this action")

    return dep


CurrentUser = Annotated[User, Depends(current_user)]
OptionalUser = Annotated[User | None, Depends(optional_user)]
AdminUser = Annotated[User, Depends(admin_user)]
SuperAdminUser = Annotated[User, Depends(super_admin_user)]
SupportUser = Annotated[User, Depends(support_user)]
StaffUser = Annotated[User, Depends(staff_user)]
