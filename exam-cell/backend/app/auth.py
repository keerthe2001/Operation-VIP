import hashlib
import hmac
import logging
import os
import secrets
import time

from fastapi import Header, HTTPException

log = logging.getLogger("examcell")

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD") or ""
if not ADMIN_PASSWORD:
    ADMIN_PASSWORD = "admin"
    log.warning("ADMIN_PASSWORD is not set; using the default password 'admin'.")

# Tokens are signed with SECRET_KEY. Without one, a random key is used and
# admins must log in again after a restart.
SECRET_KEY = (os.environ.get("SECRET_KEY") or secrets.token_hex(32)).encode()
TOKEN_TTL = 12 * 3600


def check_password(password: str) -> bool:
    return hmac.compare_digest(password.encode(), ADMIN_PASSWORD.encode())


def _sign(payload: str) -> str:
    return hmac.new(SECRET_KEY, payload.encode(), hashlib.sha256).hexdigest()


def make_token() -> str:
    payload = f"admin.{int(time.time()) + TOKEN_TTL}"
    return f"{payload}.{_sign(payload)}"


def verify_token(token: str) -> bool:
    try:
        role, expiry, sig = token.split(".")
    except ValueError:
        return False
    payload = f"{role}.{expiry}"
    return (
        role == "admin"
        and hmac.compare_digest(sig, _sign(payload))
        and expiry.isdigit()
        and int(expiry) > time.time()
    )


def require_admin(authorization: str = Header(default="")):
    token = authorization.removeprefix("Bearer ").strip()
    if not verify_token(token):
        raise HTTPException(status_code=401, detail="Admin login required")
