"""Pembuatan dan pemeriksaan JWT sesi."""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime

import jwt

from app.core.config import get_settings

ALGORITHM = "HS256"
ISSUER = "scca-backend"
AUDIENCE = "scca-web"


@dataclass(frozen=True)
class TokenClaims:
    session_id: uuid.UUID
    user_id: uuid.UUID


def create_token(claims: TokenClaims, issued_at: datetime, expires_at: datetime) -> str:
    payload = {
        "sub": str(claims.user_id),
        "jti": str(claims.session_id),
        "iat": issued_at,
        "exp": expires_at,
        "iss": ISSUER,
        "aud": AUDIENCE,
    }
    return jwt.encode(payload, get_settings().jwt_secret.get_secret_value(), ALGORITHM)


def decode_token(token: str) -> TokenClaims | None:
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["sub", "jti", "iat", "exp", "iss", "aud"]},
        )
        return TokenClaims(session_id=uuid.UUID(payload["jti"]), user_id=uuid.UUID(payload["sub"]))
    except (jwt.InvalidTokenError, ValueError):
        return None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
