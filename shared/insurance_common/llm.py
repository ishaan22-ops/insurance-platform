"""LLM access for the AI components (skill.md §12; AR-13, AR-14).

Agents depend on the `LLMClient` protocol, never on the SDK directly, so tests use
`FakeLLMClient` and production uses `AnthropicLLMClient`, `FoundryLLMClient` (Claude on
Foundry) or `OpenAICompatibleLLMClient` (OpenAI-compatible Foundry deployments such as
gpt-oss-20b, ADR-017). Every failure mode (timeout,
connection error, API error, refusal, truncation, invalid JSON) raises `LLMUnavailable`, which
agents treat as "use the deterministic rules result".
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar, Protocol
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
# Entra ID scope for Azure AI services tokens (an OAuth scope, not a secret).
AZURE_AI_ENTRA_SCOPE = "https://cognitiveservices.azure.com/.default"


class LLMUnavailable(Exception):
    """The LLM could not produce a usable answer; callers fall back to rules."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class LLMResult:
    data: dict[str, Any]
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float


class LLMClient(Protocol):
    model: str
    # False for text-only models: file blocks (PDF, image) are not sent (ADR-017).
    supports_files: bool

    def complete_json(
        self, system: str, content: list[dict], schema: dict, max_tokens: int = 2048
    ) -> LLMResult: ...


class LLMSettings(BaseModel):
    """Mixed into service settings. LLM calls are off unless explicitly enabled with a key."""

    llm_enabled: bool = False
    # anthropic: Claude API. foundry: Claude on Microsoft Foundry with Entra ID auth (ADR-015).
    # foundry-openai: an OpenAI-compatible Foundry deployment, e.g. gpt-oss-20b (ADR-017).
    llm_provider: str = Field(default="anthropic", pattern="^(anthropic|foundry|foundry-openai)$")
    # On Foundry the model is the deployment name.
    llm_model: str = DEFAULT_MODEL
    anthropic_foundry_resource: str | None = None
    foundry_token_scope: str = AZURE_AI_ENTRA_SCOPE
    # Foundry has no server-side refusal fallback; name a deployment to retry on client-side.
    llm_fallback_model: str | None = None
    # foundry-openai: endpoint link from the Foundry portal; key optional (Entra ID otherwise).
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_response_format: str = Field(default="json_object", pattern="^(json_object|json_schema)$")
    llm_effort: str = Field(default="low", pattern="^(low|medium|high|xhigh|max)$")
    llm_timeout_seconds: float = Field(default=5.0, gt=0, le=30)  # NFR-02
    # USD per million tokens for cost tracking (NFR-10); defaults are Claude Opus 5.5 list prices.
    llm_input_usd_per_mtok: float = 4.0
    llm_output_usd_per_mtok: float = 20.0


def cost_usd(result: LLMResult, settings: LLMSettings) -> float:
    return round(
        (
            result.input_tokens * settings.llm_input_usd_per_mtok
            + result.output_tokens * settings.llm_output_usd_per_mtok
        )
        / 1_000_000,
        6,
    )


class AnthropicLLMClient:
    """Claude via the official SDK with structured outputs and server-side refusal fallback."""

    FALLBACK_BETA = "server-side-fallback-2026-07-01"
    # Server-side `fallbacks` exist on the Claude API only (not on Foundry).
    server_side_fallback = True
    supports_files = True

    def __init__(self, model: str, effort: str, timeout: float, client: Any = None) -> None:
        import anthropic  # imported lazily so services without AI never need the SDK

        self.model = model
        self.effort = effort
        # One retry only: callers are latency-bounded and have a rules fallback.
        self.client = client or anthropic.Anthropic(timeout=timeout, max_retries=1)
        self._errors = (anthropic.APIError,)

    def _fallback_params(self) -> dict[str, Any]:
        if not self.server_side_fallback:
            return {}
        return {"betas": [self.FALLBACK_BETA], "fallbacks": "default"}

    def complete_json(
        self, system: str, content: list[dict], schema: dict, max_tokens: int = 2048
    ) -> LLMResult:
        start = time.perf_counter()
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": schema},
                },
                **self._fallback_params(),
            )
        except self._errors as exc:
            logger.warning("llm call failed", extra={"error": type(exc).__name__})
            raise LLMUnavailable(type(exc).__name__) from exc

        latency = (time.perf_counter() - start) * 1000
        if response.stop_reason != "end_turn":
            # refusal / max_tokens: no trustworthy JSON to parse
            logger.warning("llm stopped early", extra={"stop_reason": response.stop_reason})
            raise LLMUnavailable(str(response.stop_reason))
        text = next((b.text for b in response.content if b.type == "text"), None)
        try:
            data = json.loads(text) if text else None
        except json.JSONDecodeError as exc:
            raise LLMUnavailable("invalid_json") from exc
        if not isinstance(data, dict):
            raise LLMUnavailable("invalid_json")
        return LLMResult(
            data=data,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            latency_ms=round(latency, 2),
        )


@dataclass
class FakeLLMClient:
    """Deterministic stand-in. `responder(system, content)` returns the JSON dict to emit or
    raises LLMUnavailable; calls are recorded for assertions."""

    responder: Callable[[str, list[dict]], dict]
    model: str = "fake-model"
    supports_files: bool = True
    input_tokens: int = 500
    output_tokens: int = 100
    calls: list[tuple[str, list[dict]]] = field(default_factory=list)

    def complete_json(
        self, system: str, content: list[dict], schema: dict, max_tokens: int = 2048
    ) -> LLMResult:
        self.calls.append((system, content))
        data = self.responder(system, content)
        return LLMResult(data, self.model, self.input_tokens, self.output_tokens, 1.0)


class FoundryLLMClient(AnthropicLLMClient):
    """Claude on Microsoft Foundry (ADR-015). Same request surface as the Claude API, but
    authenticated with Microsoft Entra ID and without server-side refusal fallbacks: when a
    fallback deployment is configured the SDK's client-side middleware retries refusals."""

    server_side_fallback = False

    def __init__(
        self,
        model: str,
        effort: str,
        timeout: float,
        resource: str | None = None,
        token_scope: str = AZURE_AI_ENTRA_SCOPE,
        fallback_model: str | None = None,
        client: Any = None,
    ) -> None:
        if client is None:
            import anthropic

            middleware = (
                [anthropic.BetaRefusalFallbackMiddleware([{"model": fallback_model}])]
                if fallback_model
                else None
            )
            client = anthropic.AnthropicFoundry(
                resource=resource,  # None -> ANTHROPIC_FOUNDRY_RESOURCE / _BASE_URL
                azure_ad_token_provider=entra_token_provider(token_scope),
                timeout=timeout,
                max_retries=1,
                middleware=middleware,
            )
        super().__init__(model, effort, timeout, client=client)


def openai_v1_base_url(link: str) -> str:
    """Normalise any Foundry / Azure OpenAI endpoint link to the resource's `/openai/v1/` base.

    Accepts the resource endpoint, a project endpoint (`.../api/projects/<p>`), a full
    deployment or chat-completions URL, or a base URL that already ends in `/openai/v1`.
    Links outside Azure are returned unchanged (any OpenAI-compatible server).
    """
    parts = urlsplit(link.strip())
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("LLM_BASE_URL must be an https URL")
    if parts.hostname.endswith(
        (".openai.azure.com", ".services.ai.azure.com", ".cognitiveservices.azure.com")
    ):
        return f"https://{parts.hostname}/openai/v1/"
    return link.strip().rstrip("/") + "/"


def _json_object(text: str | None) -> dict[str, Any]:
    """Parse the model's JSON answer, tolerating a ```json fence or text around one object."""
    if not text:
        raise LLMUnavailable("invalid_json")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise LLMUnavailable("invalid_json")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMUnavailable("invalid_json") from exc
    if not isinstance(data, dict):
        raise LLMUnavailable("invalid_json")
    return data


class OpenAICompatibleLLMClient:
    """A Foundry deployment behind the OpenAI-compatible `/openai/v1/` endpoint (ADR-017),
    e.g. gpt-oss-20b. Text only: file blocks are dropped and `supports_files` is False so
    callers can decide what that means for them. Authenticates with the endpoint key when one
    is configured, otherwise with Microsoft Entra ID."""

    supports_files = False
    _EFFORT: ClassVar[dict[str, str]] = {
        "low": "low",
        "medium": "medium",
        "high": "high",
        "xhigh": "high",
        "max": "high",
    }
    # Reasoning models spend completion tokens on reasoning before the answer.
    REASONING_ALLOWANCE = 2048

    def __init__(
        self,
        model: str,
        effort: str,
        timeout: float,
        base_url: str | None = None,
        api_key: str | None = None,
        token_scope: str = AZURE_AI_ENTRA_SCOPE,
        response_format: str = "json_object",
        client: Any = None,
    ) -> None:
        import openai  # lazily: only this provider needs the SDK

        if client is None:
            if not base_url:
                raise ValueError("LLM_BASE_URL is required when LLM_PROVIDER=foundry-openai")
            client = openai.OpenAI(
                base_url=openai_v1_base_url(base_url),
                api_key=api_key or entra_token_provider(token_scope),
                timeout=timeout,
                max_retries=1,
            )
        self.client = client
        self.model = model
        self.effort = self._EFFORT[effort]
        self.response_format = response_format
        self._errors = (openai.OpenAIError,)

    def _format(self, schema: dict) -> dict[str, Any]:
        if self.response_format == "json_schema":
            return {
                "type": "json_schema",
                "json_schema": {"name": "result", "schema": schema, "strict": False},
            }
        return {"type": "json_object"}

    def complete_json(
        self, system: str, content: list[dict], schema: dict, max_tokens: int = 2048
    ) -> LLMResult:
        text = "\n\n".join(b["text"] for b in content if b.get("type") == "text")
        instructions = (
            f"{system}\n\nRespond with a single JSON object and nothing else. "
            f"It must match this JSON Schema:\n{json.dumps(schema)}"
        )
        start = time.perf_counter()
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": text},
                ],
                max_completion_tokens=max_tokens + self.REASONING_ALLOWANCE,
                reasoning_effort=self.effort,
                response_format=self._format(schema),
            )
        except self._errors as exc:
            logger.warning("llm call failed", extra={"error": type(exc).__name__})
            raise LLMUnavailable(type(exc).__name__) from exc

        latency = (time.perf_counter() - start) * 1000
        if not response.choices:
            raise LLMUnavailable("empty_response")
        choice = response.choices[0]
        if choice.finish_reason != "stop":
            # length / content_filter: no trustworthy JSON to parse
            logger.warning("llm stopped early", extra={"stop_reason": choice.finish_reason})
            raise LLMUnavailable(str(choice.finish_reason))
        data = _json_object(choice.message.content)
        usage = response.usage
        return LLMResult(
            data=data,
            model=response.model or self.model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            latency_ms=round(latency, 2),
        )


def entra_token_provider(scope: str) -> Callable[[], str]:
    """Bearer tokens from DefaultAzureCredential (az login locally, managed identity in Azure)."""
    from azure.identity import get_bearer_token_provider

    from insurance_common.azure import default_credential

    return get_bearer_token_provider(default_credential(), scope)


def build_llm_client(settings: LLMSettings) -> LLMClient | None:
    """None when AI is disabled; agents then run rules only (`source="rules"`)."""
    if not settings.llm_enabled:
        return None
    if settings.llm_provider == "foundry-openai":
        return OpenAICompatibleLLMClient(
            settings.llm_model,
            settings.llm_effort,
            settings.llm_timeout_seconds,
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value() if settings.llm_api_key else None,
            token_scope=settings.foundry_token_scope,
            response_format=settings.llm_response_format,
        )
    if settings.llm_provider == "foundry":
        return FoundryLLMClient(
            settings.llm_model,
            settings.llm_effort,
            settings.llm_timeout_seconds,
            resource=settings.anthropic_foundry_resource,
            token_scope=settings.foundry_token_scope,
            fallback_model=settings.llm_fallback_model,
        )
    return AnthropicLLMClient(settings.llm_model, settings.llm_effort, settings.llm_timeout_seconds)


def untrusted(label: str, text: str) -> str:
    """Wraps untrusted text (claim descriptions, document text) in delimiters (SEC-10)."""
    cleaned = text.replace(f"</{label}>", "")
    return f"<{label}>\n{cleaned}\n</{label}>"
