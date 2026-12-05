"""LLM adapter built on PydanticAI. The provider is selected by a string, nothing else changes.

Model spec: "<provider>:<model>"
    ollama:qwen2.5:7b-instruct   local Ollama (ollama_base_url)
    azure:<deployment-name>      Azure OpenAI (AZURE_OPENAI_ENDPOINT + Entra ID, ADR-002)
    openai:gpt-4o-mini           OpenAI API (OPENAI_API_KEY), or any OpenAI-compatible server
                                 when openai_base_url is set (vLLM, LM Studio, LiteLLM...)
    test:<anything>              PydanticAI TestModel, no network (unit tests)

The domain only sees LLMPort; which provider answers is chosen in evaluation/providers/*.yaml.
"""

import os
from contextvars import ContextVar
from dataclasses import dataclass, field

from pydantic_ai import Agent
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings


def build_model(
    spec: str,
    ollama_base_url: str = "http://localhost:11434",
    openai_base_url: str | None = None,
) -> Model:
    provider, _, name = spec.partition(":")
    if not name:
        raise ValueError(f"LLM spec '{spec}' must be '<provider>:<model>'")
    if provider == "ollama":
        from pydantic_ai.models.ollama import OllamaModel
        from pydantic_ai.providers.ollama import OllamaProvider

        return OllamaModel(name, provider=OllamaProvider(base_url=f"{ollama_base_url}/v1"))
    if provider == "azure":
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.azure import AzureProvider

        from eki.adapters.azure_openai import build_async_azure_client

        return OpenAIChatModel(
            name, provider=AzureProvider(openai_client=build_async_azure_client())
        )
    if provider == "openai":
        from pydantic_ai.models.openai import OpenAIChatModel

        if openai_base_url:
            from pydantic_ai.providers.openai import OpenAIProvider

            # Local OpenAI-compatible servers ignore the key, but the client requires one.
            api_key = os.environ.get("OPENAI_API_KEY") or "not-needed"
            return OpenAIChatModel(
                name, provider=OpenAIProvider(base_url=openai_base_url, api_key=api_key)
            )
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
    # Token usage of the last call *in the current request*. One adapter serves concurrent
    # requests, so a plain attribute would report another request's tokens; a ContextVar is
    # per asyncio task, and asyncio.wait_for (Python >= 3.12) awaits the call in that task.
    _usage: ContextVar[tuple[int, int]] = field(
        default_factory=lambda: ContextVar("eki_llm_usage", default=(0, 0))
    )
    # Model name reported by the provider (e.g. gpt-4.1-mini-2025-04-14 behind azure:chat).
    served_model: str | None = None

    @classmethod
    def from_spec(
        cls,
        spec: str,
        *,
        ollama_base_url: str = "http://localhost:11434",
        openai_base_url: str | None = None,
        temperature: float = 0.0,
        timeout_s: float = 30.0,
        max_retries: int = 1,
        max_tokens: int = 1024,
        model: Model | None = None,
    ) -> "PydanticAILLM":
        model = model or build_model(spec, ollama_base_url, openai_base_url)
        settings = ModelSettings(
            temperature=temperature,
            timeout=timeout_s,
            max_retries=max_retries,
            max_tokens=max_tokens,
        )
        agent: Agent[None, str] = Agent(model, output_type=str, model_settings=settings, retries=0)
        return cls(model_version=spec, _agent=agent)

    @property
    def last_tokens_in(self) -> int:
        return self._usage.get()[0]

    @property
    def last_tokens_out(self) -> int:
        return self._usage.get()[1]

    async def generate(self, system: str, user: str) -> str:
        result = await self._agent.run(user, instructions=system)
        usage = result.usage
        self._usage.set((usage.input_tokens or 0, usage.output_tokens or 0))
        self.served_model = result.response.model_name or self.served_model
        return result.output
