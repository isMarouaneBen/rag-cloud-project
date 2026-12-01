"""Azure Blob Storage adapter: corpus sources and read-only index snapshots (ADR-002, J11)."""

from pathlib import Path

from azure.core.credentials import TokenCredential
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient, ContainerClient, ContentSettings
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AzureBlobSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    endpoint: str = Field(default="", validation_alias="AZURE_STORAGE_BLOB_ENDPOINT")
    corpus_container: str = Field(
        default="corpus", validation_alias="AZURE_STORAGE_CORPUS_CONTAINER"
    )
    index_container: str = Field(default="index", validation_alias="AZURE_STORAGE_INDEX_CONTAINER")


def build_azure_blob_storage(
    endpoint: str | None = None,
    *,
    container: str | None = None,
    credential: TokenCredential | None = None,
    service_client: BlobServiceClient | None = None,
) -> "AzureBlobStorage":
    settings = AzureBlobSettings()
    resolved = (endpoint or settings.endpoint).strip().rstrip("/")
    if not resolved:
        raise ValueError(
            "Set AZURE_STORAGE_BLOB_ENDPOINT to the Terraform output storage_blob_endpoint."
        )
    return AzureBlobStorage(
        resolved,
        container=container or settings.index_container,
        credential=credential,
        service_client=service_client,
    )


class AzureBlobStorage:
    """Blob containers holding the corpus sources and the versioned index snapshots."""

    def __init__(
        self,
        endpoint: str,
        *,
        container: str = "index",
        credential: TokenCredential | None = None,
        service_client: BlobServiceClient | None = None,
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._container = container
        self._credential = credential
        self._service = service_client or BlobServiceClient(
            account_url=self._endpoint, credential=credential or DefaultAzureCredential()
        )

    @property
    def container_client(self) -> ContainerClient:
        return self._service.get_container_client(self._container)

    def upload_file(
        self, blob_name: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        self.container_client.upload_blob(
            name=blob_name,
            data=data,
            overwrite=True,
            content_settings=ContentSettings(content_type=content_type),
        )
        return f"{self._endpoint}/{self._container}/{blob_name}"

    def list_blobs(self, prefix: str = "") -> list[str]:
        items = self.container_client.list_blobs(name_starts_with=prefix or None)
        return sorted(item.name for item in items)

    def download_blob(self, blob_name: str) -> bytes:
        return self.container_client.download_blob(blob_name).readall()

    def upload_directory(self, directory: Path, prefix: str = "") -> list[str]:
        uploaded: list[str] = []
        for path in sorted(p for p in directory.rglob("*") if p.is_file()):
            blob_name = (
                f"{prefix.rstrip('/')}/{path.relative_to(directory).as_posix()}"
                if prefix
                else path.relative_to(directory).as_posix()
            )
            self.upload_file(blob_name, path.read_bytes())
            uploaded.append(blob_name)
        return uploaded
