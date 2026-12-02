from functools import lru_cache
from typing import Self

from pydantic import model_validator

from insurance_common.config import ServiceSettings

MIN_PROD_HASH_ITERATIONS = 600_000


class Settings(ServiceSettings):
    service_name: str = "customer-service"
    database_url: str = "sqlite:///./customer.db"

    password_hash_iterations: int = MIN_PROD_HASH_ITERATIONS
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    @model_validator(mode="after")
    def _guard_prod_hashing(self) -> Self:
        # BR-CUS-04
        if self.env == "prod" and self.password_hash_iterations < MIN_PROD_HASH_ITERATIONS:
            raise ValueError("PASSWORD_HASH_ITERATIONS below minimum for prod")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
