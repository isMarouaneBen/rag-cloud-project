import math
from datetime import timedelta

from fastapi import APIRouter, Depends, Request

from eki.api.auth import authenticate, create_token, get_api_settings
from eki.api.errors import ApiError
from eki.api.schemas import ErrorResponse, LoginRequest, TokenResponse
from eki.api.settings import ApiSettings

router = APIRouter()


@router.post(
    "/auth/login",
    response_model=TokenResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
)
async def login(
    body: LoginRequest, request: Request, settings: ApiSettings = Depends(get_api_settings)
) -> TokenResponse:
    # Keyed by username: behind the proxy every client shares one IP, and the risk is guessing
    # the password of one of the three shared demo accounts. nginx also limits per client IP.
    retry_after = request.app.state.login_limiter.hit(body.username.strip().lower())
    if retry_after is not None:
        raise ApiError(
            429,
            "rate_limited",
            "Trop de tentatives de connexion, réessayez dans un instant.",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )
    role = authenticate(body.username, body.password, settings)
    if role is None:
        # Same answer for unknown user, disabled account and wrong password.
        raise ApiError(401, "invalid_credentials", "Identifiants invalides.")
    token, expires_in = create_token(
        body.username,
        role,
        secret=request.app.state.jwt_secret,
        ttl=timedelta(minutes=settings.jwt_ttl_minutes),
    )
    return TokenResponse(
        access_token=token, expires_in=expires_in, role=role, username=body.username
    )
