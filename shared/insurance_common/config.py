"""Settings every service shares (docs/service-map.md, environment variables)."""

from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from insurance_common.auth import DEFAULT_DEV_SECRET, JWTSettings


class ServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    service_name: str
    env: str = "dev"
    log_level: str = "INFO"
    database_url: str

    jwt_secret: str = DEFAULT_DEV_SECRET
    jwt_issuer: str = "insurance-platform"
    jwt_audience: str = "insurance-api"
    jwt_expire_minutes: int = 30

    event_bus: str = Field(default="memory", pattern="^(memory|sqlite|rabbitmq)$")
    event_store_path: str = "./events.db"  # EVENT_BUS=sqlite (local dev, ADR-011)
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"

    @model_validator(mode="after")
    def _guard_prod_secret(self) -> Self:
        # SEC-07
        if self.env == "prod" and (
            self.jwt_secret == DEFAULT_DEV_SECRET or len(self.jwt_secret) < 32
        ):
            raise ValueError("JWT_SECRET must be set to a strong secret in prod")
        return self

    @property
    def jwt(self) -> JWTSettings:
        return JWTSettings(
            secret=self.jwt_secret,
            issuer=self.jwt_issuer,
            audience=self.jwt_audience,
            expire_minutes=self.jwt_expire_minutes,
        )
