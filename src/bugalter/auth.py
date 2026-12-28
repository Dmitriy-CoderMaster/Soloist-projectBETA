import hashlib
import hmac
import os
import secrets

from sqlalchemy.orm import Session
from starlette.requests import Request

from bugalter.models import User

ITERATIONS = 120_000


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), ITERATIONS)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    check = hash_password(password, salt)
    return hmac.compare_digest(check, stored)


def current_user(request: Request, session: Session) -> User | None:
    uid = request.session.get("user_id")
    if not uid:
        return None
    user = session.get(User, uid)
    return user if user and user.is_active else None


def session_secret() -> str:
    configured = os.environ.get("BUGALTER_SECRET")
    if configured:
        if len(configured) < 32:
            raise RuntimeError("BUGALTER_SECRET must contain at least 32 characters")
        return configured
    if os.environ.get("BUGALTER_ENV", "").lower() == "production":
        raise RuntimeError("BUGALTER_SECRET must be set in production")
    return "development-" + secrets.token_urlsafe(32)


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def valid_csrf(request: Request, token: str | None) -> bool:
    expected = request.session.get("csrf_token")
    return bool(expected and token and hmac.compare_digest(str(expected), str(token)))
