"""Azure access with Microsoft Entra ID (ADR-015, ADR-016), or a connection string where RBAC
cannot be used (ADR-017).

`DefaultAzureCredential` resolves to managed identity in Azure, environment service-principal
variables in containers, or `az login` on a developer machine. One credential per process lets
its token cache serve every client. The SDKs are imported lazily so services that do not use
Azure never need them.
"""

from functools import cache
from typing import Any


@cache
def default_credential() -> Any:
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential()


def blob_container(account_url: str | None, container: str, connection_string: Any = None) -> Any:
    """An `azure.storage.blob.ContainerClient`. A connection string (str or SecretStr, holding an
    account key or SAS) wins; otherwise the account URL with Entra ID."""
    from azure.storage.blob import ContainerClient

    if connection_string is not None:
        secret = getattr(connection_string, "get_secret_value", lambda: connection_string)()
        if secret:
            return ContainerClient.from_connection_string(secret, container)
    if not account_url:
        raise ValueError(
            "AZURE_STORAGE_ACCOUNT_URL or AZURE_STORAGE_CONNECTION_STRING is required for Blob"
        )
    return ContainerClient(account_url, container, credential=default_credential())


def ensure_container(client: Any) -> bool:
    """Create the container if missing. Returns False when that is not allowed (for example,
    the identity has data access but the container is provisioned by infrastructure code)."""
    from azure.core.exceptions import AzureError, ResourceExistsError

    try:
        client.create_container()
    except ResourceExistsError:
        pass
    except AzureError:
        return False
    return True
