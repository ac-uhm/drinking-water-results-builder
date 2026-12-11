"""The course model gateway: a Pydantic AI model for each model name, from LLM_BASE_URL and LLM_API_KEY.

Claude models use Pydantic AI's own Claude model on the gateway's Claude-style route, so prompt caching can
be asked for (4.1.1 section 7); every other model uses the OpenAI-style route, which caches by itself.
"""

import os

from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

MODELS = ("claude-haiku-5.5", "gpt-4.1-nano")  # the models the app's gateway key may use


def gateway_model(name: str) -> Model:
    base_url, api_key = os.environ["LLM_BASE_URL"], os.environ["LLM_API_KEY"]
    if name.startswith("claude"):
        # The Claude SDK adds /v1/messages itself.
        origin = base_url.rstrip("/").removesuffix("/v1")
        return AnthropicModel(name, provider=AnthropicProvider(base_url=origin, api_key=api_key))
    return OpenAIChatModel(name, provider=OpenAIProvider(base_url=base_url, api_key=api_key))


def model_settings(name: str) -> ModelSettings:
    """Claude caches only when asked: its automatic marker lets each request in a run reuse the one before
    (D-092). OpenAI models cache by themselves."""
    if name.startswith("claude"):
        return AnthropicModelSettings(anthropic_cache=True)
    return ModelSettings()
