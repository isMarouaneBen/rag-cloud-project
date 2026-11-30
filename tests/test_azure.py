from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from eki.adapters.embeddings import azure as azure_openai_module
from eki.adapters.embeddings import build_embedder
from eki.adapters.embeddings.azure import AzureEmbedder


def row(index, value=2.0, dims=1536):
    return SimpleNamespace(index=index, embedding=[value] + [0.0] * (dims - 1))


def test_azure_batches_orders_and_normalizes():
    client = Mock()
    client.embeddings.create.side_effect = [
        SimpleNamespace(data=[row(1, -3), row(0)]),
        SimpleNamespace(data=[row(0)]),
    ]
    embedder = AzureEmbedder(client=client, batch_size=2)
    vectors = np.asarray(embedder.embed(["bonjour", "congés", "VPN"]))
    assert vectors.shape == (3, 1536)
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1)
    assert vectors[:, 0].tolist() == [1.0, -1.0, 1.0]
    assert client.embeddings.create.call_args_list[0].kwargs == {
        "model": "embeddings",
        "input": ["bonjour", "congés"],
        "dimensions": 1536,
        "encoding_format": "float",
    }
    assert client.embeddings.create.call_args_list[1].kwargs["input"] == ["VPN"]


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [row(1)],
        [row(0), row(0)],
        [row(0, dims=1024)],
        [row(0, 0)],
        [row(0, float("nan"))],
        [row(0, float("inf"))],
    ],
)
def test_azure_rejects_malformed_vectors(rows):
    client = Mock()
    client.embeddings.create.return_value = SimpleNamespace(data=rows)
    with pytest.raises(ValueError):
        AzureEmbedder(client=client).embed(["document"])


def test_azure_empty_input_and_service_failure():
    client = Mock()
    embedder = AzureEmbedder(client=client)
    assert embedder.embed([]) == []
    client.embeddings.create.assert_not_called()
    client.embeddings.create.side_effect = RuntimeError("service unavailable")
    with pytest.raises(RuntimeError, match="service unavailable"):
        embedder.embed(["text"])


@pytest.mark.parametrize(
    "endpoint", ["", "http://insecure.example", "https://<resource>/"]
)
def test_azure_missing_endpoint_fails_before_credentials(
    monkeypatch, tmp_path, endpoint
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", endpoint)
    credential = Mock()
    monkeypatch.setattr(
        "eki.adapters.embeddings.azure.DefaultAzureCredential", credential
    )
    with pytest.raises(ValueError, match="Terraform output openai_endpoint"):
        build_embedder("azure:embeddings")
    credential.assert_not_called()


def test_azure_dotenv_endpoint_and_entra_only(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
    monkeypatch.delenv("OPENAI_API_VERSION", raising=False)
    (tmp_path / ".env").write_text(
        "AZURE_OPENAI_ENDPOINT=https://eki-test.openai.azure.com/\n", encoding="utf-8"
    )
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "must-not-be-used")
    credential = Mock()
    token_provider = Mock(return_value="unit-test-token")
    provider_factory = Mock(return_value=token_provider)
    monkeypatch.setattr(
        "eki.adapters.embeddings.azure.DefaultAzureCredential",
        Mock(return_value=credential),
    )
    monkeypatch.setattr(
        "eki.adapters.embeddings.azure.get_bearer_token_provider", provider_factory
    )
    options = azure_openai_module._client_options()
    assert "api_key" not in options
    assert options["azure_endpoint"] == "https://eki-test.openai.azure.com"
    assert options["api_version"] == "2024-10-21"
    assert options["azure_ad_token_provider"] is token_provider
    provider_factory.assert_called_once_with(
        credential, "https://cognitiveservices.azure.com/.default"
    )
    token_provider.assert_not_called()


def test_azure_factory_uses_azure_embedder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://eki-test.openai.azure.com/")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    embedder = build_embedder("azure:embeddings")
    assert embedder.model_name == "azure:embeddings"
    assert embedder.dims == 1536
