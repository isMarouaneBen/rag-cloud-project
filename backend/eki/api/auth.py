"""Demo authentication: three fixed accounts, HS256 JWT, role trusted only from a verified token."""

import hmac
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from eki.api.errors import ApiError
from eki.api.settings import ApiSettings
from eki.domain.models import Role

AUDIENCE = "eki-api"
ISSUER = "eki"
ALGORITHM = "HS256"
DEMO_ACCOUNTS: dict[str, Role] = {"it": Role.IT, "rh": Role.RH, "admin": Role.ADMIN}


class TokenClaims(BaseModel):
    sub: str
    role: Role
    exp: int


def create_token(
    username: str,
    role: Role,
    *,
    secret: str,
    ttl: timedelta,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Signed token and its lifetime in seconds."""
    issued = now or datetime.now(UTC)
    payload = {
        "sub": username,
        "role": role.value,
        "iat": int(issued.timestamp()),
        "exp": int((issued + ttl).timestamp()),
        "aud": AUDIENCE,
        "iss": ISSUER,
    }
    return jwt.encode(payload, secret, algorithm=ALGORITHM), int(ttl.total_seconds())


def decode_token(token: str, secret: str) -> TokenClaims:
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "role", "aud", "iss"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise ApiError(401, "token_expired", "Session expirée, reconnectez-vous.") from exc
    except jwt.PyJWTError as exc:
        raise ApiError(401, "invalid_token", "Jeton invalide.") from exc
    try:
        role = Role(payload["role"])
    except (ValueError, KeyError, TypeError) as exc:
        # Unknown role: the ACL fails closed too, but refuse the request before any retrieval.
        raise ApiError(403, "role_not_allowed", "Rôle non autorisé.") from exc
    return TokenClaims(sub=str(payload["sub"]), role=role, exp=int(payload["exp"]))


def authenticate(username: str, password: str, settings: ApiSettings) -> Role | None:
    """Constant-time comparison; None for unknown user, disabled account or bad password."""
    role = DEMO_ACCOUNTS.get(username)
    expected = settings.demo_password(username) if role else None
    if expected is None:
        # Still burn a comparison so unknown users cost the same as wrong passwords.
        hmac.compare_digest(password.encode(), b"\0" * 16)
        return None
    return role if hmac.compare_digest(password.encode(), expected.encode()) else None


def get_api_settings(request: Request) -> ApiSettings:
    return request.app.state.api_settings


# auto_error=False keeps our {error, detail, trace_id} 401; the scheme adds Swagger's Authorize.
bearer = HTTPBearer(auto_error=False, bearerFormat="JWT", scheme_name="DemoToken")


def get_current_user(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)
) -> TokenClaims:
    token = credentials.credentials.strip() if credentials else ""
    if not token or " " in token:
        raise ApiError(401, "missing_token", "Authentification requise.")
    return decode_token(token, request.app.state.jwt_secret)
