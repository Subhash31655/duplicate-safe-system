"""Authentication, session management, CSRF protection, rate limiting, and ownership guards."""

import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

import models
from database import SessionLocal

SESSION_COOKIE_NAME = "ds_session"
DEFAULT_SESSION_HOURS = 24
REMEMBER_ME_DAYS = 7
EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_auth_secret() -> str:
    secret = os.getenv("AUTH_SECRET", "").strip()
    if len(secret) < 32:
        raise RuntimeError("AUTH_SECRET must be configured with at least 32 characters")
    return secret


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_email(email: str) -> str:
    cleaned = email.strip()
    if not cleaned or len(cleaned) > 255 or not EMAIL_REGEX.match(cleaned):
        raise HTTPException(status_code=400, detail="Please provide a valid email address")
    return cleaned


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    n, r, p = 16384, 8, 1
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=32,
    )
    return f"$scrypt${n}${r}${p}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        parts = stored_hash.split("$")
        if len(parts) != 7 or parts[1] != "scrypt":
            return False
        n = int(parts[2])
        r = int(parts[3])
        p = int(parts[4])
        salt = bytes.fromhex(parts[5])
        expected = bytes.fromhex(parts[6])
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False


def hash_session_token(raw_token: str) -> str:
    return hmac.new(
        get_auth_secret().encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def create_session(
    db: Session,
    user: models.User,
    remember_me: bool = False,
) -> tuple[str, models.UserSession]:
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    ttl = (
        timedelta(days=REMEMBER_ME_DAYS)
        if remember_me
        else timedelta(hours=DEFAULT_SESSION_HOURS)
    )
    session_obj = models.UserSession(
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        csrf_token=csrf_token,
        expires_at=datetime.now(timezone.utc) + ttl,
    )
    db.add(session_obj)
    db.flush()
    return raw_token, session_obj


def set_session_cookie(
    response: Response,
    raw_token: str,
    remember_me: bool = False,
) -> None:
    secure_cookie = os.getenv("COOKIE_SECURE", "false").strip().lower() == "true"
    max_age = REMEMBER_ME_DAYS * 86400 if remember_me else DEFAULT_SESSION_HOURS * 3600
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    secure_cookie = os.getenv("COOKIE_SECURE", "false").strip().lower() == "true"
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
    )


def serialize_user(user: models.User, csrf_token: str | None = None) -> dict:
    payload = {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "must_change_password": bool(user.must_change_password),
    }
    if csrf_token is not None:
        payload["csrf_token"] = csrf_token
    return payload


class LoginRateLimiter:
    """Thread-safe sliding-window rate limiter for authentication attempts."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 60):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> list[float]:
        cutoff = now - self.window_seconds
        recent = [ts for ts in self._attempts.get(key, []) if ts > cutoff]
        if recent:
            self._attempts[key] = recent
        else:
            self._attempts.pop(key, None)
        return recent

    def check_allowed(self, client_ip: str, identifier: str = "") -> None:
        now = time.monotonic()
        key = f"{client_ip}:{identifier}"
        with self._lock:
            recent = self._prune(key, now)
            if len(recent) >= self.max_attempts:
                retry_after = max(1, int(self.window_seconds - (now - recent[0])) + 1)
                raise HTTPException(
                    status_code=429,
                    detail="Too many login attempts. Please try again later.",
                    headers={"Retry-After": str(retry_after)},
                )

    def record_failure(self, client_ip: str, identifier: str = "") -> None:
        now = time.monotonic()
        key = f"{client_ip}:{identifier}"
        with self._lock:
            recent = self._prune(key, now)
            recent.append(now)
            self._attempts[key] = recent

    def reset(self, client_ip: str, identifier: str = "") -> None:
        key = f"{client_ip}:{identifier}"
        with self._lock:
            self._attempts.pop(key, None)


login_rate_limiter = LoginRateLimiter(max_attempts=5, window_seconds=60)


def get_client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def get_session_and_user(
    request: Request,
    db: Session = Depends(get_db),
) -> tuple[models.UserSession, models.User]:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    token_hash = hash_session_token(raw_token)
    session_obj = (
        db.query(models.UserSession)
        .filter(models.UserSession.token_hash == token_hash)
        .first()
    )

    if not session_obj or session_obj.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    expires_at = session_obj.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Session expired")

    user = (
        db.query(models.User)
        .filter(models.User.id == session_obj.user_id)
        .first()
    )
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User account inactive")

    return session_obj, user


def get_current_user(
    session_and_user: tuple[models.UserSession, models.User] = Depends(get_session_and_user),
) -> models.User:
    return session_and_user[1]


def require_active_workspace_user(
    current_user: models.User = Depends(get_current_user),
) -> models.User:
    if current_user.must_change_password:
        raise HTTPException(
            status_code=403,
            detail="Password change required before accessing workspace",
        )
    return current_user


def verify_csrf(
    request: Request,
    session_and_user: tuple[models.UserSession, models.User] = Depends(get_session_and_user),
) -> models.User:
    session_obj, user = session_and_user
    allowed_origins = {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    }
    origin = request.headers.get("origin")
    if origin and origin not in allowed_origins:
        raise HTTPException(status_code=403, detail="Origin not allowed")

    header_token = request.headers.get("x-csrf-token", "")
    if not header_token or not hmac.compare_digest(header_token, session_obj.csrf_token):
        raise HTTPException(status_code=403, detail="CSRF token missing or invalid")

    return user


def require_workspace_write_user(
    user: models.User = Depends(verify_csrf),
) -> models.User:
    if user.must_change_password:
        raise HTTPException(
            status_code=403,
            detail="Password change required before modifying workspace",
        )
    return user


def get_owned_dataset(
    db: Session,
    dataset_id: int,
    current_user: models.User,
) -> models.Dataset:
    dataset = db.query(models.Dataset).filter(models.Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found")
    if dataset.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied")
    return dataset


def get_owned_group(
    db: Session,
    duplicate_group_id: int,
    current_user: models.User,
) -> tuple[models.DuplicateGroup, models.Dataset]:
    group = (
        db.query(models.DuplicateGroup)
        .filter(models.DuplicateGroup.id == duplicate_group_id)
        .first()
    )
    if not group:
        raise HTTPException(status_code=404, detail="Duplicate group not found")
    dataset = get_owned_dataset(db, group.dataset_id, current_user)
    return group, dataset


def get_owned_diagnostic(
    db: Session,
    diagnostic_id: int,
    current_user: models.User,
) -> tuple[models.MergeDiagnostic, models.DuplicateGroup, models.Dataset]:
    diagnostic = (
        db.query(models.MergeDiagnostic)
        .filter(models.MergeDiagnostic.id == diagnostic_id)
        .first()
    )
    if not diagnostic:
        raise HTTPException(status_code=404, detail="Diagnostic not found")
    group, dataset = get_owned_group(db, diagnostic.duplicate_group_id, current_user)
    return diagnostic, group, dataset


def get_owned_possible_duplicate(
    db: Session,
    possible_duplicate_id: int,
    current_user: models.User,
) -> tuple[models.PossibleDuplicate, models.Dataset]:
    possible_duplicate = (
        db.query(models.PossibleDuplicate)
        .filter(models.PossibleDuplicate.id == possible_duplicate_id)
        .first()
    )
    if not possible_duplicate:
        raise HTTPException(status_code=404, detail="Possible duplicate not found")
    dataset = get_owned_dataset(db, possible_duplicate.dataset_id, current_user)
    return possible_duplicate, dataset
