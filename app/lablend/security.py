"""Passwords, API tokens and request authentication.

* Passwords are hashed with scrypt (Python standard library) and a random salt.
* API tokens are random strings shown to the user once; only their SHA-256
  hash is stored, so a database leak does not reveal usable tokens.
* Every API request is authenticated either by a browser session cookie or by
  an "Authorization: Bearer <token>" header (used by scripts, the MCP server
  and AI clients). Read-only tokens cannot call endpoints that change data.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import ApiToken, User

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1
TOKEN_PREFIX = "ll_"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt_hex, digest_hex = stored.split("$")
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt_hex), n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


def new_token() -> tuple[str, str]:
    """Return (raw token to show once, hash to store)."""
    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    return raw, hash_token(raw)


@dataclass
class Principal:
    """Who is calling, and with which permission level."""

    user: User
    scope: str   # "read" or "write"
    via: str     # "session" or "token"

    @property
    def can_write(self) -> bool:
        return self.scope == "write"


def _unauthorized(message: str = "Authentication required") -> HTTPException:
    return HTTPException(status_code=401, detail=message, headers={"WWW-Authenticate": "Bearer"})


def get_principal(request: Request, db: Session) -> Principal | None:
    header = request.headers.get("authorization")
    if header:
        scheme, _, value = header.partition(" ")
        if scheme.lower() != "bearer" or not value.strip():
            raise _unauthorized("Use the header 'Authorization: Bearer <token>'")
        token = db.scalar(
            select(ApiToken).where(ApiToken.token_hash == hash_token(value.strip()), ApiToken.revoked_at.is_(None))
        )
        if token is None:
            raise _unauthorized("Invalid or revoked token")
        token.last_used_at = datetime.now(timezone.utc)
        db.commit()
        return Principal(user=token.user, scope=token.scope, via="token")

    user_id = request.session.get("user_id")
    if user_id:
        user = db.get(User, user_id)
        if user is not None:
            return Principal(user=user, scope="write", via="session")
    return None


def require_user(request: Request, db: Session = Depends(get_db)) -> Principal:
    principal = get_principal(request, db)
    if principal is None:
        raise _unauthorized()
    return principal


def require_write(principal: Principal = Depends(require_user)) -> Principal:
    if not principal.can_write:
        raise HTTPException(status_code=403, detail="This token is read-only")
    return principal


def require_technician(principal: Principal = Depends(require_user)) -> Principal:
    if not principal.user.is_technician:
        raise HTTPException(status_code=403, detail="Technician role required")
    return principal


def require_technician_write(principal: Principal = Depends(require_write)) -> Principal:
    if not principal.user.is_technician:
        raise HTTPException(status_code=403, detail="Technician role required")
    return principal
