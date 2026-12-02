from decimal import Decimal
from functools import lru_cache

from pydantic import Field, SecretStr

from insurance_common.config import ServiceSettings
from insurance_common.llm import LLMSettings


class Settings(ServiceSettings, LLMSettings):
    service_name: str = "fraud-service"
    database_url: str = "sqlite:///./fraud.db"

    # BR-FRD-01 / BR-FRS-04: keep equal to claim-service's defaults.
    fraud_review_amount_threshold: Decimal = Decimal("100000")
    fraud_review_score_threshold: float = Field(default=0.70, ge=0, le=1)

    # Similar-claim retrieval (skill.md §12.1, ADR-014/015). Off by default.
    rag_enabled: bool = False
    narrative_reuse_min_similarity: float = Field(default=0.85, ge=0, le=1)
    narrative_retrieval_top_k: int = Field(default=5, ge=1, le=5)
    narrative_store: str = Field(default="local", pattern="^(local|blob)$")
    narrative_store_path: str = "./narratives"
    azure_storage_account_url: str | None = None  # https://<account>.blob.core.windows.net
    narrative_container: str = "fraud-narratives"
    azure_storage_connection_string: SecretStr | None = None  # key / SAS option (ADR-017)
    narrative_cache_seconds: float = Field(default=60, ge=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
