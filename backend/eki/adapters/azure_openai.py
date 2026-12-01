"""Keyless Azure OpenAI clients for the Terraform deployments (ADR-002)."""

from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import AsyncAzureOpenAI, AzureOpenAI
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AzureOpenAISettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    endpoint: str = Field(default="", validation_alias="AZURE_OPENAI_ENDPOINT")
    api_version: str = Field(default="2024-10-21", validation_alias="OPENAI_API_VERSION")


def _client_options() -> dict:
    settings = AzureOpenAISettings()
    endpoint = settings.endpoint.strip().rstrip("/")
    if not endpoint or "<" in endpoint or not endpoint.startswith("https://"):
        raise ValueError(
            "Set AZURE_OPENAI_ENDPOINT to Terraform output openai_endpoint "
            "(https://<resource>.openai.azure.com/), then authenticate with Entra ID."
        )
    credential = DefaultAzureCredential()
    return {
        "azure_endpoint": endpoint,
        "api_version": settings.api_version,
        # Explicit token provider selects Entra ID, ignoring resource keys in the environment.
        "azure_ad_token_provider": get_bearer_token_provider(
            credential, "https://cognitiveservices.azure.com/.default"
        ),
        "timeout": 60.0,
        "max_retries": 2,
    }


def build_azure_client() -> AzureOpenAI:
    return AzureOpenAI(**_client_options())


def build_async_azure_client() -> AsyncAzureOpenAI:
    return AsyncAzureOpenAI(**_client_options())
