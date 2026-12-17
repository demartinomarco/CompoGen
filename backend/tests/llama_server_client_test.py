"""Tests of LlamaServerClient in external mode (remote llama-server / llama-swap), no network."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from uml_generator.domains.inference import ChatMessage, PromptRequest, StopReason
from uml_generator.domains.models import (
    LlamaCPPParams,
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)
from uml_generator.inference.clients.llama_server_client import (
    LlamaServerClient,
    normalize_openai_base_url,
)

GRAMMAR_PATH = Path(__file__).resolve().parents[1] / "resources/prompt/generation/grammar.gbnf"
USAGE = SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)


class FakeEndpoint:
    """Stands in for the OpenAI client and records the calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._chat))
        self.completions = SimpleNamespace(create=self._text)

    def _chat(self, **kwargs):
        self.calls.append(("chat", kwargs))
        message = SimpleNamespace(content="```plantuml\n@startuml\n@enduml\n```", tool_calls=None,
                                  model_extra={})
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="stop")],
            usage=USAGE,
            model="served/model:Q8_0",
            system_fingerprint="b1234",
        )

    def _text(self, **kwargs):
        self.calls.append(("text", kwargs))
        return SimpleNamespace(
            choices=[SimpleNamespace(text=" [A] -- I_I\n@enduml", finish_reason="length")],
            usage=USAGE,
            model="served/model:Q8_0",
            system_fingerprint=None,
        )


def make_config(prompt_format: PromptFormat, *, gcd: bool) -> ModelConfig:
    return ModelConfig(
        task_type=TaskType.GENERATION,
        prompt_format=prompt_format,
        model_host=ModelHost.LLAMACPP,
        model="qwen3.5-9b",
        few_shot_k=0,
        grammar_prompting=False,
        dataset_item="d/i",
        seed=1,
        llamacpp=LlamaCPPParams(
            temperature=0.3,
            top_k=1,
            max_new_tokens=128,
            repeat_penalty=1.15,
            stop=["@enduml"],
            grammar_constrained_generation=gcd,
            grammar_path=str(GRAMMAR_PATH),
        ),
    )


@pytest.fixture
def endpoint() -> FakeEndpoint:
    return FakeEndpoint()


@pytest.fixture
def client(endpoint: FakeEndpoint) -> LlamaServerClient:
    client = LlamaServerClient(base_url="http://llm:8080/v1", api_key="k")
    client._client = endpoint
    return client


CHAT_REQUEST = PromptRequest(messages=[ChatMessage(role="user", content="spec")])
TEXT_REQUEST = PromptRequest(prompt_text="**System ID 1**\n\nspec\n\n```plantuml\n@startuml\n")


@pytest.mark.parametrize("gcd", [True, False])
def test_chat_path_sends_model_name_and_grammar(client, endpoint, gcd) -> None:
    result = client.generate(make_config(PromptFormat.CHAT, gcd=gcd), CHAT_REQUEST)

    ((kind, kwargs),) = endpoint.calls
    assert kind == "chat"
    assert kwargs["model"] == "qwen3.5-9b"  # the real name, used by llama-swap routing
    assert kwargs["messages"] == [{"role": "user", "content": "spec"}]
    body = kwargs["extra_body"]
    assert ("grammar" in body) is gcd
    if gcd:
        assert body["grammar"] == GRAMMAR_PATH.read_text(encoding="utf-8")
    assert body["chat_template_kwargs"] == {"enable_thinking": False, "preserve_thinking": False}
    assert body["top_k"] == 1 and body["repeat_penalty"] == 1.15
    assert result.metadata.stop_reason == StopReason.STOP


@pytest.mark.parametrize("gcd", [True, False])
def test_text_path_uses_completions_with_grammar(client, endpoint, gcd) -> None:
    result = client.generate(make_config(PromptFormat.TEXT, gcd=gcd), TEXT_REQUEST)

    ((kind, kwargs),) = endpoint.calls
    assert kind == "text"
    assert kwargs["model"] == "qwen3.5-9b"
    assert kwargs["prompt"] == TEXT_REQUEST.prompt_text
    assert kwargs["max_tokens"] == 128 and kwargs["stop"] == ["@enduml"]
    assert kwargs["temperature"] == 0.3
    body = kwargs["extra_body"]
    assert ("grammar" in body) is gcd
    # no chat-template fields on the raw completion path
    assert "chat_template_kwargs" not in body and "parse_tool_calls" not in body
    assert result.text == " [A] -- I_I\n@enduml"  # returned as is, like LlamaCPPClient
    assert result.metadata.stop_reason == StopReason.MAX_TOKENS
    assert result.metadata.token_usage.total_tokens == 15


def test_generation_info_records_the_served_model(client, endpoint) -> None:
    client.generate(make_config(PromptFormat.CHAT, gcd=False), CHAT_REQUEST)

    info = client.generation_info()
    assert info["requested_model"] == "qwen3.5-9b"
    assert info["served_model"] == "served/model:Q8_0"
    assert info["endpoint"] == "chat/completions"


def test_generation_info_is_per_thread_and_carried_in_the_stream(client, endpoint) -> None:
    import threading

    client.generate(make_config(PromptFormat.CHAT, gcd=False), CHAT_REQUEST)
    seen: list[object] = []
    worker = threading.Thread(target=lambda: seen.append(client.generation_info()))
    worker.start()
    worker.join()
    assert seen == [None]  # another request's thread doesn't see this request's info

    events = list(client.stream_generate(make_config(PromptFormat.CHAT, gcd=False), CHAT_REQUEST))
    metadata = [e for e in events if e.type == "metadata"][0]
    assert metadata.data["generation_info"]["served_model"] == "served/model:Q8_0"


def test_model_override_is_still_supported_for_the_replication_cli(endpoint) -> None:
    client = LlamaServerClient(model_override="local")
    client._client = endpoint

    client.generate(make_config(PromptFormat.CHAT, gcd=False), CHAT_REQUEST)

    assert endpoint.calls[0][1]["model"] == "local"


@pytest.mark.parametrize(
    "url, expected",
    [
        ("http://llm:8080", "http://llm:8080/v1"),
        ("http://llm:8080/", "http://llm:8080/v1"),
        ("http://llm:8080/v1", "http://llm:8080/v1"),
        ("https://host/proxy/v1/", "https://host/proxy/v1"),
    ],
)
def test_normalize_base_url(url, expected) -> None:
    assert normalize_openai_base_url(url) == expected


def test_from_env_creates_an_external_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLAMA_CPP_BASE_URL", "http://llm:8080")
    monkeypatch.setenv("LLAMA_CPP_API_KEY", "token")

    client = LlamaServerClient.from_env()

    assert client._server_manager is None
    assert client._model_override is None
    assert client._base_url == "http://llm:8080/v1"
    assert client._api_key == "token"


def test_from_env_requires_the_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLAMA_CPP_BASE_URL", raising=False)

    with pytest.raises(ValueError, match="LLAMA_CPP_BASE_URL"):
        LlamaServerClient.from_env()
