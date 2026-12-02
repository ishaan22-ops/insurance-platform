from functools import lru_cache

from pydantic import Field, SecretStr

from insurance_common.config import ServiceSettings
from insurance_common.llm import LLMSettings


class Settings(ServiceSettings, LLMSettings):
    service_name: str = "document-service"
    database_url: str = "sqlite:///./document.db"

    # local: STORAGE_ROOT on disk. blob: private Azure Blob container, Entra ID (ADR-016).
    storage_backend: str = Field(default="local", pattern="^(local|blob)$")
    storage_root: str = "./storage"
    azure_storage_account_url: str | None = None  # https://<account>.blob.core.windows.net
    documents_container: str = "claim-documents"
    azure_storage_connection_string: SecretStr | None = None  # key / SAS option (ADR-017)
    max_upload_bytes: int = 10 * 1024 * 1024  # BR-DOC-05
    max_documents_per_claim: int = 20  # BR-DOC-10

    claim_service_url: str = "http://localhost:8003"
    customer_service_url: str = "http://localhost:8001"
    http_timeout_seconds: float = Field(default=3.0, gt=0, le=3.0)  # AR-05


@lru_cache
def get_settings() -> Settings:
    return Settings()
