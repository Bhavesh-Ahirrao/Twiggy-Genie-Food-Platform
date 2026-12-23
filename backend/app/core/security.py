"""Password hashing (Argon2id), JWT management, and opaque token hashing."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any, Dict, Optional
import uuid

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

_password_hasher = PasswordHash.recommended()


class TokenError(Exception):
    """Raised when a bearer JWT cannot be verified."""


def hash_password(plain_password: str) -> str:
    """Hash a plain-text password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plain-text password against its stored Argon2id hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return _password_hasher.verify(plain_password, password_hash)
    except Exception:
        return False


def create_access_token(
    *,
    user_id: str,
    token_version: int,
    token_type: str = "access",
    expires_minutes: Optional[int] = None,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> str:
    """Create a signed JWT bearer token bound to a single user and token_version."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    ttl_minutes = (
        expires_minutes
        if expires_minutes is not None
        else (
            settings.jwt_eval_token_expire_minutes
            if token_type == "eval"
            else settings.jwt_access_token_expire_minutes
        )
    )
    payload: Dict[str, Any] = {
        "sub": user_id,
        "ver": token_version,
        "typ": token_type,
        "jti": str(uuid.uuid4()),
        "iss": settings.jwt_issuer,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl_minutes)).timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> Dict[str, Any]:
    """Decode and validate a signed JWT bearer token."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "exp", "iat", "ver", "typ"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Invalid authentication token") from exc

    if not isinstance(payload.get("sub"), str) or not payload["sub"]:
        raise TokenError("Token subject is invalid")
    if payload.get("typ") not in ("access", "eval"):
        raise TokenError("Token type is not permitted")
    return payload


def generate_opaque_token(prefix: str = "tg_cfm_") -> str:
    """Generate a high-entropy opaque token for confirmations or external clients."""
    return f"{prefix}{secrets.token_urlsafe(32)}"


def hash_opaque_token(raw_token: str) -> str:
    """Compute keyed HMAC-SHA256 hash of an opaque token for safe database storage."""
    settings = get_settings()
    key = settings.effective_token_pepper.encode("utf-8")
    return hmac.new(key, raw_token.encode("utf-8"), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    """Constant-time string comparison."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
