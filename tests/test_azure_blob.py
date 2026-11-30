from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from eki.adapters.storage.azure_blob import (
    AzureBlobSettings,
    AzureBlobStorage,
    build_azure_blob_storage,
)


class FakeContainerClient:
    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}
        self.name = "index"

    def upload_blob(
        self, name, data, overwrite=False, content_settings=None, **kwargs
    ) -> Mock:
        self.blobs[name] = data
        return Mock()

    def list_blobs(self, name_starts_with=None, include=None, **kwargs):
        prefix = name_starts_with or ""
        return [
            SimpleNamespace(name=n) for n in sorted(self.blobs) if n.startswith(prefix)
        ]

    def download_blob(self, name):
        downloader = Mock()
        downloader.readall.return_value = self.blobs[name]
        return downloader


class FakeServiceClient:
    def __init__(self) -> None:
        self.container = FakeContainerClient()

    def get_container_client(self, container: str):
        self.container.name = container
        return self.container


def test_azure_blob_settings_defaults():
    settings = AzureBlobSettings()
    assert settings.endpoint == ""
    assert settings.corpus_container == "corpus"
    assert settings.index_container == "index"


def test_azure_blob_upload_and_download():
    fake = FakeServiceClient()
    storage = AzureBlobStorage(
        "https://steki6ro1zt.blob.core.windows.net/",
        container="corpus",
        service_client=fake,
    )
    url = storage.upload_file("public/charte.md", b"# Charte")
    assert url == "https://steki6ro1zt.blob.core.windows.net/corpus/public/charte.md"
    assert fake.container.blobs["public/charte.md"] == b"# Charte"
    assert storage.download_blob("public/charte.md") == b"# Charte"
    assert storage.list_blobs(prefix="public/") == ["public/charte.md"]
    assert storage.list_blobs() == ["public/charte.md"]


def test_azure_blob_upload_directory(tmp_path: Path):
    fake = FakeServiceClient()
    storage = AzureBlobStorage(
        "https://steki6ro1zt.blob.core.windows.net/",
        container="index",
        service_client=fake,
    )
    snap = tmp_path / "snap"
    snap.mkdir()
    (snap / "manifest.json").write_text("{}", encoding="utf-8")
    (snap / "public.faiss").write_bytes(b"faiss")
    uploaded = storage.upload_directory(snap, prefix="v20260101-000000")
    assert uploaded == [
        "v20260101-000000/manifest.json",
        "v20260101-000000/public.faiss",
    ]
    assert fake.container.blobs["v20260101-000000/manifest.json"] == b"{}"
    assert fake.container.blobs["v20260101-000000/public.faiss"] == b"faiss"


def test_azure_blob_storage_requires_endpoint():
    with pytest.raises(ValueError, match="AZURE_STORAGE_BLOB_ENDPOINT"):
        build_azure_blob_storage("")
