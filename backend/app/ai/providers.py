"""Provider-independent AI plugins. Keys stay on the server and are never returned or logged.

Add a provider by subclassing `Provider` and decorating it with `@register`.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

import anthropic
import httpx

from app.core.config import get_settings

# Models that accept server-side refusal fallbacks / the effort parameter.
FALLBACK_MODELS = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5", "claude-sonnet-5-6", "claude-sonnet-5-5")
NO_EFFORT_MODELS = ("claude-haiku-4-5", "claude-sonnet-4-5")


class AIError(Exception):
    pass


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    model: str
    stop_reason: str = "end_turn"


class Provider(ABC):
    name: str
    label: str
    local: bool

    @abstractmethod
    def default_model(self) -> str: ...

    @abstractmethod
    def configured(self) -> bool: ...

    @abstractmethod
    async def list_models(self) -> list[str]: ...

    @abstractmethod
    async def complete(self, system: str, messages: list[dict], model: str, max_tokens: int = 16000) -> Completion: ...


PROVIDERS: dict[str, type[Provider]] = {}


def register(cls: type[Provider]) -> type[Provider]:
    PROVIDERS[cls.name] = cls
    return cls


@register
class ClaudeProvider(Provider):
    name, label, local = "claude", "Claude API (Anthropic)", False

    def default_model(self) -> str:
        return get_settings().anthropic_model

    def configured(self) -> bool:
        return bool(get_settings().anthropic_api_key.get_secret_value())

    def _client(self) -> anthropic.AsyncAnthropic:
        settings = get_settings()
        # With no key the SDK still finds an `ant auth login` profile.
        key = settings.anthropic_api_key.get_secret_value() or None
        return anthropic.AsyncAnthropic(api_key=key, base_url=settings.anthropic_base_url, timeout=180)

    async def list_models(self) -> list[str]:
        try:
            async with self._client() as client:
                return [model.id async for model in client.models.list()]
        except anthropic.AnthropicError as exc:
            raise AIError(_explain(exc)) from exc
        except TypeError as exc:  # no credential could be resolved
            raise AIError("No Claude credentials. Run `ant auth login` or set ANTHROPIC_API_KEY.") from exc

    async def complete(self, system: str, messages: list[dict], model: str, max_tokens: int = 16000) -> Completion:
        options: dict = {"model": model, "max_tokens": max_tokens, "system": system, "messages": messages}
        if not model.startswith(NO_EFFORT_MODELS):
            options["output_config"] = {"effort": "medium"}
        if model.startswith(FALLBACK_MODELS):
            options |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        try:
            async with self._client() as client:
                async with client.beta.messages.stream(**options) as stream:
                    response = await stream.get_final_message()
        except anthropic.AnthropicError as exc:
            raise AIError(_explain(exc)) from exc
        except TypeError as exc:
            if "authentication" not in str(exc).lower():
                raise
            raise AIError("No Claude credentials. Run `ant auth login` or set ANTHROPIC_API_KEY.") from exc
        if response.stop_reason == "refusal":
            raise AIError("The model declined this request.")
        text = "".join(block.text for block in response.content if block.type == "text")
        if response.stop_reason == "max_tokens":
            text += "\n\n[Answer truncated at the token limit]"
        usage = response.usage
        tokens_in = usage.input_tokens + (usage.cache_read_input_tokens or 0) + (usage.cache_creation_input_tokens or 0)
        return Completion(text, tokens_in, usage.output_tokens, response.model, response.stop_reason or "")


def _explain(exc: anthropic.AnthropicError) -> str:
    if isinstance(exc, anthropic.AuthenticationError):
        return "Claude rejected the credentials. Run `ant auth login` or check ANTHROPIC_API_KEY."
    if isinstance(exc, anthropic.NotFoundError):
        return "Claude does not know that model id."
    if isinstance(exc, anthropic.RateLimitError):
        return "Claude rate limit reached. Wait and try again."
    if isinstance(exc, anthropic.APIStatusError):
        return f"Claude API error {exc.status_code}."
    if isinstance(exc, anthropic.APIConnectionError):
        return "Cannot reach the Claude API."
    return f"Claude client error: {type(exc).__name__}"


@register
class OllamaProvider(Provider):
    name, label, local = "ollama", "Ollama (local)", True

    def default_model(self) -> str:
        return get_settings().ollama_model

    def configured(self) -> bool:
        return bool(get_settings().ollama_url)

    async def _call(self, method: str, path: str, **kwargs) -> dict:
        try:
            async with httpx.AsyncClient(base_url=get_settings().ollama_url, timeout=300, trust_env=False) as client:
                response = await client.request(method, path, **kwargs)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as exc:
            raise AIError(f"Ollama error {exc.response.status_code}. Is the model pulled (`ollama pull`)?") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise AIError("Cannot reach Ollama. Start it with `ollama serve`.") from exc

    async def list_models(self) -> list[str]:
        return [m["name"] for m in (await self._call("GET", "/api/tags")).get("models", [])]

    async def complete(self, system: str, messages: list[dict], model: str, max_tokens: int = 4000) -> Completion:
        data = await self._call("POST", "/api/chat", json={
            "model": model, "stream": False, "options": {"num_predict": max_tokens},
            "messages": [{"role": "system", "content": system}, *messages],
        })
        return Completion(
            (data.get("message") or {}).get("content", ""), data.get("prompt_eval_count", 0),
            data.get("eval_count", 0), data.get("model", model),
        )


def get_provider(name: str, local_only: bool = False) -> Provider:
    if name not in PROVIDERS:
        raise AIError(f"Unknown AI provider '{name}'")
    provider = PROVIDERS[name]()
    if (local_only or get_settings().local_only) and not provider.local:
        raise AIError("Local-only mode is on, so cloud AI providers are disabled.")
    return provider
