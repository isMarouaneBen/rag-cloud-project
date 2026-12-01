"""LLM adapter built on PydanticAI. The provider is selected by a string, nothing else changes.

Model spec: "<provider>:<model>"
    ollama:qwen2.5:7b-instruct   local Ollama, OpenAI-compatible endpoint (fallback C)
    azure:<deployment-name>      Azure OpenAI / Foundry (Entra ID or API key)
    openai:gpt-4o-mini           OpenAI API (needs OPENAI_API_KEY)
    test:<anything>              PydanticAI TestModel, no network (unit tests)
"""

import asyncio
import os
from dataclasses import dataclass

from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings


def build_model(spec: str, ollama_base_url: str = "http://localhost:11434") -> Model:
    provider, _, name = spec.partition(":")
    if provider == "ollama":
        from pydantic_ai.models.ollama import OllamaModel
        from pydantic_ai.providers.ollama import OllamaProvider

        return OllamaModel(name, provider=OllamaProvider(base_url=f"{ollama_base_url}/v1"))
    if provider == "azure":
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider
        from openai import AsyncAzureOpenAI
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.azure import AzureProvider

        if os.getenv("AZURE_OPENAI_API_KEY"):
            return OpenAIChatModel(name, provider=AzureProvider())
        token_provider = get_bearer_token_provider(
            DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
        )

        async def azure_token() -> str:
            return await asyncio.to_thread(token_provider)

        client = AsyncAzureOpenAI(azure_ad_token_provider=azure_token)
        return OpenAIChatModel(name, provider=AzureProvider(openai_client=client))
    if provider == "openai":
        from pydantic_ai.models.openai import OpenAIChatModel

        return OpenAIChatModel(name)
    if provider == "test":
        from pydantic_ai.models.test import TestModel

        return TestModel(custom_output_text=name or "test answer")
    raise ValueError(f"Unknown LLM provider '{provider}' in '{spec}' (ollama|azure|openai|test)")


@dataclass
class PydanticAILLM:
    """LLMPort implementation: a tool-less agent, string output, bounded timeout and retries."""

    model_version: str
    _agent: Agent[None, str]
    last_tokens_in: int = 0
    last_tokens_out: int = 0

    @classmethod
    def from_spec(
        cls,
        spec: str,
        *,
        ollama_base_url: str = "http://localhost:11434",
        temperature: float = 0.0,
        timeout_s: float = 30.0,
        max_retries: int = 1,
        model: Model | None = None,
    ) -> "PydanticAILLM":
        model = model or build_model(spec, ollama_base_url)
        settings = ModelSettings(
            temperature=temperature, timeout=timeout_s, max_retries=max_retries
        )
        agent: Agent[None, str] = Agent(model, output_type=str, model_settings=settings, retries=0)
        return cls(model_version=spec, _agent=agent)

    async def generate(self, system: str, user: str) -> str:
        result = await self._agent.run(user, instructions=system)
        usage = result.usage
        self.last_tokens_in = usage.input_tokens or 0
        self.last_tokens_out = usage.output_tokens or 0
        return result.output
