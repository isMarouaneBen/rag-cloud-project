from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from eki.adapters.storage.azure_blob import (
    AzureBlobSettings,
    AzureBlobStorage,
    build_azure_blob_storage,
)


@pytest.fixture(autouse=True)
def _isolated_blob_env(monkeypatch, tmp_path):
    """AzureBlobSettings reads AZURE_STORAGE_* and ./.env: keep the developer's values out."""
    for name in (
        "AZURE_STORAGE_BLOB_ENDPOINT",
        "AZURE_STORAGE_CORPUS_CONTAINER",
        "AZURE_STORAGE_INDEX_CONTAINER",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)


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
        "https://stexample.blob.core.windows.net/",
        container="corpus",
        service_client=fake,
    )
    url = storage.upload_file("public/charte.md", b"# Charte")
    assert url == "https://stexample.blob.core.windows.net/corpus/public/charte.md"
    assert fake.container.blobs["public/charte.md"] == b"# Charte"
    assert storage.download_blob("public/charte.md") == b"# Charte"
    assert storage.list_blobs(prefix="public/") == ["public/charte.md"]
    assert storage.list_blobs() == ["public/charte.md"]


def test_azure_blob_upload_directory(tmp_path: Path):
    fake = FakeServiceClient()
    storage = AzureBlobStorage(
        "https://stexample.blob.core.windows.net/",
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


class RecordingStore:
    def __init__(self, fail: Exception | None = None) -> None:
        self.uploaded: list[str] = []
        self.fail = fail

    def upload_file(self, blob_name: str, data: bytes) -> str:
        if self.fail is not None:
            raise self.fail
        self.uploaded.append(blob_name)
        return blob_name


def _snapshot(tmp_path: Path) -> tuple[Path, Path]:
    corpus = tmp_path / "corpus"
    (corpus / "public").mkdir(parents=True)
    (corpus / "public" / "charte.md").write_text("# Charte", encoding="utf-8")
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    for name in (
        "manifest.json",
        "public.faiss",
        "public.jsonl",
        "ingestion_report.json",
    ):
        (index_dir / name).write_text("{}", encoding="utf-8")
    return corpus, index_dir


def test_publish_to_blob_uploads_manifest_last(tmp_path: Path):
    from eki.cli import _publish_to_blob
    from eki.domain.models import Scope

    corpus, index_dir = _snapshot(tmp_path)
    corpus_store, index_store = RecordingStore(), RecordingStore()
    _publish_to_blob(
        [(Scope.PUBLIC, corpus / "public" / "charte.md")],
        corpus,
        index_dir,
        "v1",
        corpus_store=corpus_store,
        index_store=index_store,
    )
    assert corpus_store.uploaded == ["public/charte.md"]
    assert index_store.uploaded == [
        "v1/public.faiss",
        "v1/public.jsonl",
        "v1/manifest.json",
    ]


def test_publish_to_blob_reports_azure_errors_cleanly(tmp_path: Path, capsys):
    import typer
    from azure.core.exceptions import ClientAuthenticationError
    from eki.cli import _publish_to_blob
    from eki.domain.models import Scope

    corpus, index_dir = _snapshot(tmp_path)
    failing = RecordingStore(fail=ClientAuthenticationError("no token"))
    with pytest.raises(typer.Exit) as exc:
        _publish_to_blob(
            [(Scope.PUBLIC, corpus / "public" / "charte.md")],
            corpus,
            index_dir,
            "v1",
            corpus_store=failing,
            index_store=RecordingStore(),
        )
    assert exc.value.exit_code == 1
    err = capsys.readouterr().err
    assert "ClientAuthenticationError" in err
    assert "no token" not in err
