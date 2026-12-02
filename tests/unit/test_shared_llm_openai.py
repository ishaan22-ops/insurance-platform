"""ADR-017: OpenAI-compatible Foundry deployments (gpt-oss-20b) and key-based Azure access."""

import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import httpx
import openai
import pytest
from pydantic import SecretStr

from insurance_common import azure as azure_module
from insurance_common import llm as llm_module
from insurance_common.llm import (
    LLMSettings,
    LLMUnavailable,
    OpenAICompatibleLLMClient,
    build_llm_client,
    openai_v1_base_url,
)

pytestmark = pytest.mark.unit

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}}


class RecordingCompletions:
    def __init__(self, content='{"ok": true}', finish_reason="stop", error=None):
        self.content, self.finish_reason, self.error = content, finish_reason, error
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason=self.finish_reason,
                    message=SimpleNamespace(content=self.content),
                )
            ],
            model=kwargs["model"],
            usage=SimpleNamespace(prompt_tokens=40, completion_tokens=7),
        )


def client_with(completions, **kw):
    fake = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return OpenAICompatibleLLMClient("gpt-oss-20b", "low", 5.0, client=fake, **kw)


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        ("https://res.services.ai.azure.com/", "https://res.services.ai.azure.com/openai/v1/"),
        (
            "https://res.services.ai.azure.com/api/projects/proj",
            "https://res.services.ai.azure.com/openai/v1/",
        ),
        (
            "https://res.openai.azure.com/openai/deployments/gpt-oss-20b/chat/completions"
            "?api-version=2025-01-01-preview",
            "https://res.openai.azure.com/openai/v1/",
        ),
        (
            "https://res.cognitiveservices.azure.com/openai/v1",
            "https://res.cognitiveservices.azure.com/openai/v1/",
        ),
        ("https://llm.internal.example/v1", "https://llm.internal.example/v1/"),
    ],
)
def test_foundry_links_normalise_to_openai_v1(link, expected):
    assert openai_v1_base_url(link) == expected


def test_plain_http_link_refused():
    with pytest.raises(ValueError):
        openai_v1_base_url("http://res.openai.azure.com/")


def test_request_is_text_only_json_with_reasoning_allowance():
    completions = RecordingCompletions()
    client = client_with(completions)
    content = [
        {"type": "document", "source": {"type": "base64", "data": "JVBERi0="}},
        {"type": "text", "text": "claim text"},
    ]
    result = client.complete_json("You are an assessor.", content, SCHEMA, max_tokens=1000)
    assert result.data == {"ok": True}
    assert (result.input_tokens, result.output_tokens) == (40, 7)
    sent = completions.kwargs
    assert sent["messages"][1] == {"role": "user", "content": "claim text"}
    assert '"ok"' in sent["messages"][0]["content"]  # schema in the instructions
    assert sent["response_format"] == {"type": "json_object"}
    assert sent["reasoning_effort"] == "low"
    assert sent["max_completion_tokens"] == 1000 + client.REASONING_ALLOWANCE
    assert client.supports_files is False


def test_json_schema_mode():
    completions = RecordingCompletions()
    client_with(completions, response_format="json_schema").complete_json("s", [], SCHEMA)
    assert completions.kwargs["response_format"]["json_schema"]["schema"] == SCHEMA


@pytest.mark.parametrize(
    "content",
    ['```json\n{"ok": true}\n```', 'Here you go: {"ok": true} done'],
)
def test_fenced_or_wrapped_json_is_accepted(content):
    result = client_with(RecordingCompletions(content)).complete_json("s", [], SCHEMA)
    assert result.data == {"ok": True}


@pytest.mark.parametrize(
    ("completions", "reason"),
    [
        (RecordingCompletions(finish_reason="length"), "length"),
        (RecordingCompletions(finish_reason="content_filter"), "content_filter"),
        (RecordingCompletions(content="no json here"), "invalid_json"),
        (RecordingCompletions(content="[1, 2]"), "invalid_json"),
        (RecordingCompletions(content="{not json}"), "invalid_json"),
        (RecordingCompletions(content=None), "invalid_json"),
        (
            RecordingCompletions(
                error=openai.APIConnectionError(
                    request=httpx.Request("POST", "https://res.openai.azure.com/openai/v1/")
                )
            ),
            "APIConnectionError",
        ),
    ],
)
def test_every_failure_becomes_llm_unavailable(completions, reason):
    with pytest.raises(LLMUnavailable) as info:
        client_with(completions).complete_json("s", [], SCHEMA)
    assert info.value.reason == reason


def test_build_uses_key_when_given_and_entra_otherwise(monkeypatch):
    made = []
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: made.append(kw) or SimpleNamespace())
    monkeypatch.setattr(llm_module, "entra_token_provider", lambda scope: f"provider:{scope}")
    base = {
        "llm_enabled": True,
        "llm_provider": "foundry-openai",
        "llm_model": "gpt-oss-20b",
        "llm_base_url": "https://res.services.ai.azure.com/api/projects/p",
    }
    keyed = build_llm_client(LLMSettings(**base, llm_api_key=SecretStr("k-123")))
    assert isinstance(keyed, OpenAICompatibleLLMClient)
    assert made[0]["api_key"] == "k-123"
    assert made[0]["base_url"] == "https://res.services.ai.azure.com/openai/v1/"
    build_llm_client(LLMSettings(**base))
    assert made[1]["api_key"].startswith("provider:https://cognitiveservices")


def test_base_url_required():
    with pytest.raises(ValueError):
        build_llm_client(
            LLMSettings(llm_enabled=True, llm_provider="foundry-openai", llm_model="m")
        )


def test_api_key_never_shown_in_settings_repr():
    settings = LLMSettings(llm_api_key=SecretStr("super-secret-key"))
    assert "super-secret-key" not in repr(settings)


def test_blob_connection_string_wins_over_account_url(monkeypatch):
    from azure.storage.blob import ContainerClient

    seen = []
    monkeypatch.setattr(
        ContainerClient,
        "from_connection_string",
        classmethod(lambda cls, s, c: seen.append((s, c)) or "from-conn"),
    )
    conn = SecretStr("DefaultEndpointsProtocol=https;AccountName=a;AccountKey=eA==")
    assert azure_module.blob_container("https://a.blob.core.windows.net", "c", conn) == "from-conn"
    assert seen == [(conn.get_secret_value(), "c")]
    with pytest.raises(ValueError):
        azure_module.blob_container(None, "c", SecretStr(""))


def _dev_module():
    path = Path(__file__).resolve().parents[2] / "scripts" / "dev.py"
    spec = importlib.util.spec_from_file_location("dev_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dev_dotenv_loader_never_overrides_shell(tmp_path, monkeypatch):
    dev = _dev_module()
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nLLM_MODEL=gpt-oss-20b\nexport STORAGE_BACKEND='blob'\n"
        'LLM_API_KEY="abc=def"\nRAG_ENABLED=from-file\nnot a setting\n',
        "utf-8",
    )
    for key in ("LLM_MODEL", "STORAGE_BACKEND", "LLM_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("RAG_ENABLED", "true")
    loaded = dev.load_dotenv(env_file)
    assert sorted(loaded) == ["LLM_API_KEY", "LLM_MODEL", "STORAGE_BACKEND"]
    assert os.environ["STORAGE_BACKEND"] == "blob"
    assert os.environ["LLM_API_KEY"] == "abc=def"
    assert os.environ["RAG_ENABLED"] == "true"
    status = "\n".join(dev.describe_azure())
    assert "abc=def" not in status
    assert dev.load_dotenv(tmp_path / "missing.env") == []
    for key in loaded:  # load_dotenv wrote os.environ directly; undo for other tests
        monkeypatch.delenv(key, raising=False)
