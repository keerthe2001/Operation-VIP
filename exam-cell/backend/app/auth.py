"""Admin login.

The password starts as ADMIN_PASSWORD (environment). Once changed on the settings page it is
stored as a salted PBKDF2 hash in the settings table and the environment value no longer
works. Tokens carry a short fingerprint of the current password, so changing the password
signs out every other session.
"""

import base64
import hashlib
import hmac
import logging
import os
import secrets
import time

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from . import db as dbmod
from .models import Setting

log = logging.getLogger("examcell")

ENV_PASSWORD = os.environ.get("ADMIN_PASSWORD") or ""
if not ENV_PASSWORD:
    ENV_PASSWORD = "admin"
    log.warning("ADMIN_PASSWORD is not set; using the default password 'admin'.")

# Tokens are signed with SECRET_KEY. Without one, a random key is used and
# admins must log in again after a restart.
SECRET_KEY = (os.environ.get("SECRET_KEY") or secrets.token_hex(32)).encode()
TOKEN_TTL = 12 * 3600
ITERATIONS = 200_000
HASH_KEY = "admin_password_hash"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def _check_hash(password: str, stored: str) -> bool:
    try:
        _algo, iters, salt, dk = stored.split("$")
        got = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(iters))
        return hmac.compare_digest(got, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


def stored_hash(db: Session) -> str:
    s = db.get(Setting, HASH_KEY)
    return s.value if s and s.value else ""


def check_password(db: Session, password: str) -> bool:
    h = stored_hash(db)
    if h:
        return _check_hash(password, h)
    return hmac.compare_digest(password.encode(), ENV_PASSWORD.encode())


def set_password(db: Session, password: str) -> None:
    s = db.get(Setting, HASH_KEY)
    if s:
        s.value = hash_password(password)
    else:
        db.add(Setting(key=HASH_KEY, value=hash_password(password)))


def _version(db: Session) -> str:
    """Fingerprint of the current password; changes whenever the password does."""
    basis = stored_hash(db) or ("env:" + ENV_PASSWORD)
    return hmac.new(SECRET_KEY, basis.encode(), hashlib.sha256).hexdigest()[:12]


def _sign(payload: str) -> str:
    return hmac.new(SECRET_KEY, payload.encode(), hashlib.sha256).hexdigest()


def make_token(db: Session) -> str:
    payload = f"admin.{int(time.time()) + TOKEN_TTL}.{_version(db)}"
    return f"{payload}.{_sign(payload)}"


def verify_token(db: Session, token: str) -> bool:
    try:
        role, expiry, version, sig = token.split(".")
    except ValueError:
        return False
    payload = f"{role}.{expiry}.{version}"
    return (
        role == "admin"
        and hmac.compare_digest(sig, _sign(payload))
        and expiry.isdigit()
        and int(expiry) > time.time()
        and hmac.compare_digest(version, _version(db))
    )


def require_admin(authorization: str = Header(default=""), db: Session = Depends(dbmod.get_db)):
    token = authorization.removeprefix("Bearer ").strip()
    if not verify_token(db, token):
        raise HTTPException(status_code=401, detail="Admin login required")
