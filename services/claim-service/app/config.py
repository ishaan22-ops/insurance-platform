from decimal import Decimal
from functools import lru_cache

from pydantic import Field

from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "claim-service"
    database_url: str = "sqlite:///./claim.db"

    policy_service_url: str = "http://localhost:8002"
    policy_service_timeout_seconds: float = Field(default=3.0, gt=0, le=3.0)  # AR-05

    # BR-FRD-01: configurable fraud review thresholds
    fraud_review_amount_threshold: Decimal = Decimal("100000")
    fraud_review_score_threshold: float = Field(default=0.70, ge=0, le=1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
