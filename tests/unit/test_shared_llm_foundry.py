"""ADR-015: Claude on Microsoft Foundry through the shared LLM client."""

from types import SimpleNamespace

import anthropic
import pytest

from insurance_common import llm as llm_module
from insurance_common.llm import (
    AnthropicLLMClient,
    FoundryLLMClient,
    LLMSettings,
    LLMUnavailable,
    build_llm_client,
)

pytestmark = pytest.mark.unit


class RecordingMessages:
    def __init__(self, stop_reason="end_turn"):
        self.kwargs = None
        self.stop_reason = stop_reason

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text='{"ok": true}')],
            model=kwargs["model"],
            usage=SimpleNamespace(input_tokens=10, output_tokens=2),
        )


def fake_client(messages):
    return SimpleNamespace(beta=SimpleNamespace(messages=messages))


def test_claude_api_client_requests_server_side_fallback():
    messages = RecordingMessages()
    AnthropicLLMClient("claude-opus-5-5", "low", 5, client=fake_client(messages)).complete_json(
        "sys", [{"type": "text", "text": "hi"}], {"type": "object"}
    )
    assert messages.kwargs["fallbacks"] == "default"
    assert messages.kwargs["betas"] == [AnthropicLLMClient.FALLBACK_BETA]


def test_foundry_client_omits_server_side_fallback():
    messages = RecordingMessages()
    client = FoundryLLMClient("claude-opus-5-5", "low", 5, client=fake_client(messages))
    result = client.complete_json("sys", [{"type": "text", "text": "hi"}], {"type": "object"})
    assert "fallbacks" not in messages.kwargs and "betas" not in messages.kwargs
    assert messages.kwargs["output_config"]["format"]["type"] == "json_schema"
    assert result.data == {"ok": True}


def test_foundry_refusal_falls_back_to_rules():
    client = FoundryLLMClient(
        "claude-opus-5-5", "low", 5, client=fake_client(RecordingMessages("refusal"))
    )
    with pytest.raises(LLMUnavailable):
        client.complete_json("sys", [], {"type": "object"})


def test_build_foundry_client_uses_entra_and_optional_middleware(monkeypatch):
    scopes = []
    monkeypatch.setattr(
        llm_module, "entra_token_provider", lambda scope: scopes.append(scope) or (lambda: "tok")
    )
    settings = LLMSettings(
        llm_enabled=True,
        llm_provider="foundry",
        anthropic_foundry_resource="contoso-ai",
        llm_fallback_model="claude-opus-4-8",
    )
    client = build_llm_client(settings)
    assert isinstance(client, FoundryLLMClient)
    assert isinstance(client.client, anthropic.AnthropicFoundry)
    assert str(client.client.base_url) == "https://contoso-ai.services.ai.azure.com/anthropic/"
    assert scopes == ["https://cognitiveservices.azure.com/.default"]

    no_fallback = build_llm_client(settings.model_copy(update={"llm_fallback_model": None}))
    assert isinstance(no_fallback, FoundryLLMClient)


def test_default_provider_is_claude_api(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    client = build_llm_client(LLMSettings(llm_enabled=True))
    assert type(client) is AnthropicLLMClient
    assert build_llm_client(LLMSettings()) is None


def test_provider_value_is_validated():
    with pytest.raises(ValueError):
        LLMSettings(llm_provider="openai")
