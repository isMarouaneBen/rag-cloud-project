"""API-only settings. Environment (and .env) only: never a YAML layer, because secrets live here.

EKI_ENV=prod is the default and fails closed: no JWT secret -> the app refuses to start; a demo
account without a configured password is disabled. EKI_ENV=dev enables the documented demo
passwords; EKI_ENV=test additionally tolerates a missing secret (a random one is generated).
"""

import secrets
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_DEMO_PASSWORDS = {"it": "it-demo", "rh": "rh-demo", "admin": "admin-demo"}


class ApiSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EKI_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "prod"] = "prod"
    jwt_secret: SecretStr | None = None
    jwt_ttl_minutes: int = Field(default=60, gt=0, le=24 * 60)
    demo_password_it: SecretStr | None = None
    demo_password_rh: SecretStr | None = None
    demo_password_admin: SecretStr | None = None
    api_request_timeout_s: float = Field(default=30.0, gt=0, allow_inf_nan=False)
    api_max_body_bytes: int = Field(default=16_384, gt=0)
    api_rate_limit_per_minute: int = Field(default=30, ge=0)  # per user on /api/query; 0 = off
    # Login attempts per username per minute (brute force on the shared demo accounts); 0 = off.
    login_rate_limit_per_minute: int = Field(default=10, ge=0)
    log_format: Literal["json", "text"] = "json"
    frontend_dir: Path = Path("frontend/dist")
    cors_origins: str = ""  # comma-separated; empty = same-origin only, no CORS middleware
    api_docs: bool | None = None  # Swagger UI; None = enabled outside prod only

    @property
    def docs_enabled(self) -> bool:
        return self.api_docs if self.api_docs is not None else self.env != "prod"

    @field_validator("jwt_secret")
    @classmethod
    def _secret_long_enough(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError("EKI_JWT_SECRET must be at least 32 characters")
        return value

    def resolve_secret(self) -> str:
        """The HS256 key. Fails closed outside tests."""
        if self.jwt_secret is not None:
            return self.jwt_secret.get_secret_value()
        if self.env == "test":
            return secrets.token_hex(32)
        raise RuntimeError(
            'EKI_JWT_SECRET is required (python -c "import secrets; print(secrets.token_hex(32))")'
        )

    def demo_password(self, username: str) -> str | None:
        """Configured password for a demo account, dev default when allowed, None = disabled."""
        configured = {
            "it": self.demo_password_it,
            "rh": self.demo_password_rh,
            "admin": self.demo_password_admin,
        }.get(username)
        if configured is not None:
            return configured.get_secret_value()
        if self.env in ("dev", "test"):
            return DEV_DEMO_PASSWORDS.get(username)
        return None

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]
