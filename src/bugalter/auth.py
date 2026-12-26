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
    return session.get(User, uid)


def session_secret() -> str:
    return os.environ.get("BUGALTER_SECRET", "bugalter-dev-secret-change-me")
