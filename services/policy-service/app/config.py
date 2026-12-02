from functools import lru_cache

from insurance_common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "policy-service"
    database_url: str = "sqlite:///./policy.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
