"""G13/G14: token streaming of LlamaServerClient (opt-in ``stream_tokens``), no network."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from llama_server_client_test import CHAT_REQUEST, TEXT_REQUEST, USAGE, FakeEndpoint, make_config
from uml_generator.domains.models import PromptFormat
from uml_generator.inference.clients import llama_server_client as module
from uml_generator.inference.clients.llama_server_client import LlamaServerClient
from uml_generator.inference.streaming import collect_generation_stream

DIAGRAM = "```plantuml\n@startuml\n[A] -- I_I\n@enduml\n```"


def chunk(content=None, reasoning=None, finish=None, usage=None):
    choices = [] if content is None and reasoning is None and finish is None else [SimpleNamespace(
        delta=SimpleNamespace(content=content, reasoning_content=reasoning, model_extra={}),
        finish_reason=finish,
    )]
    return SimpleNamespace(choices=choices, usage=usage, model="served/model:Q8_0", system_fingerprint="b1")


class FakeStream:
    def __init__(self, chunks) -> None:
        self.chunks = list(chunks)
        self.closed = False
        self.served = 0

    def __iter__(self):
        for c in self.chunks:
            if self.closed:
                return
            self.served += 1
            yield c

    def close(self) -> None:
        self.closed = True


class StreamingEndpoint(FakeEndpoint):
    def __init__(self, chunks) -> None:
        super().__init__()
        self.stream = FakeStream(chunks)

    def _chat(self, **kwargs):
        if kwargs.get("stream"):
            self.calls.append(("chat-stream", kwargs))
            return self.stream
        return super()._chat(**kwargs)


CHUNKS = [
    chunk(reasoning="Two "), chunk(reasoning="components."),
    *[chunk(content=c) for c in ("```plantuml\n@startuml\n", "[A] -- I_I\n", "@enduml\n```")],
    chunk(finish="stop"), chunk(usage=USAGE),
]


@pytest.fixture(autouse=True)
def flush_every_chunk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "DELTA_FLUSH_SECONDS", 0.0)


def make_client(endpoint, *, stream_tokens=True) -> LlamaServerClient:
    client = LlamaServerClient(base_url="http://llm:8080/v1", api_key="k", stream_tokens=stream_tokens)
    client._client = endpoint
    return client


def test_streams_deltas_then_the_same_final_events() -> None:
    endpoint = StreamingEndpoint(CHUNKS)
    events = list(make_client(endpoint).stream_generate(make_config(PromptFormat.CHAT, gcd=False), CHAT_REQUEST))
    kind, kwargs = endpoint.calls[0]
    assert kind == "chat-stream" and kwargs["stream_options"] == {"include_usage": True}
    deltas = [e.data for e in events if e.type == "delta"]
    assert "".join(d["content"] for d in deltas if d["channel"] == "thinking") == "Two components."
    assert "".join(d["content"] for d in deltas if d["channel"] == "output") == DIAGRAM
    # Deltas come first; the authoritative events follow, in the blocking path's order.
    assert [e.type for e in events if e.type != "delta"] == ["thinking", "output", "metadata"]
    assert all(e.type == "delta" for e in events[:len(deltas)])

    result, _, _ = collect_generation_stream(events)
    assert result.text == DIAGRAM
    assert result.thoughts == ["Two components."]
    assert result.metadata.token_usage.total_tokens == 15
    assert result.metadata.raw_finish_reason == "stop"
    metadata_event = events[-1]
    assert metadata_event.data["generation_info"]["served_model"] == "served/model:Q8_0"
    assert endpoint.stream.closed


def test_streamed_result_equals_the_blocking_result() -> None:
    """The streamed assembly yields the same output, thinking and stop reason as `generate`."""
    config = make_config(PromptFormat.CHAT, gcd=False)
    blocking = LlamaServerClient(base_url="http://llm:8080/v1", api_key="k")
    blocking._client = FakeEndpoint()
    expected, _, _ = collect_generation_stream(blocking.stream_generate(config, CHAT_REQUEST))

    chunks = [chunk(content="```plantuml\n@startuml\n@enduml\n```"), chunk(finish="stop"), chunk(usage=USAGE)]
    streamed, _, _ = collect_generation_stream(
        make_client(StreamingEndpoint(chunks)).stream_generate(config, CHAT_REQUEST))
    assert streamed.text == expected.text
    assert streamed.thoughts == expected.thoughts
    assert streamed.metadata == expected.metadata


def test_length_finish_is_reported() -> None:
    chunks = [chunk(content="[A] -- "), chunk(finish="length"), chunk(usage=USAGE)]
    result, _, _ = collect_generation_stream(
        make_client(StreamingEndpoint(chunks)).stream_generate(make_config(PromptFormat.CHAT, gcd=False),
                                                               CHAT_REQUEST))
    assert result.metadata.raw_finish_reason == "length"


def test_closing_the_stream_early_closes_the_http_response() -> None:
    endpoint = StreamingEndpoint(CHUNKS)
    events = make_client(endpoint).stream_generate(make_config(PromptFormat.CHAT, gcd=False), CHAT_REQUEST)
    assert next(events).type == "delta"
    events.close()  # the client disconnected (G14)
    assert endpoint.stream.closed
    assert endpoint.stream.served < len(CHUNKS)


def test_off_by_default_and_for_text_prompts() -> None:
    endpoint = StreamingEndpoint(CHUNKS)
    events = list(make_client(endpoint, stream_tokens=False).stream_generate(
        make_config(PromptFormat.CHAT, gcd=False), CHAT_REQUEST))
    assert endpoint.calls[0][0] == "chat" and not any(e.type == "delta" for e in events)

    endpoint = StreamingEndpoint(CHUNKS)
    events = list(make_client(endpoint).stream_generate(make_config(PromptFormat.TEXT, gcd=False), TEXT_REQUEST))
    assert endpoint.calls[0][0] == "text" and not any(e.type == "delta" for e in events)


def test_deltas_are_coalesced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "DELTA_FLUSH_SECONDS", 3600.0)
    events = list(make_client(StreamingEndpoint(CHUNKS)).stream_generate(
        make_config(PromptFormat.CHAT, gcd=False), CHAT_REQUEST))
    deltas = [e.data for e in events if e.type == "delta"]
    assert deltas == [{"channel": "thinking", "content": "Two components."},
                      {"channel": "output", "content": DIAGRAM}]


def test_services_enable_token_streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    from uml_generator.api.generation_service import GenerationService

    monkeypatch.setenv("LLAMA_CPP_BASE_URL", "http://llm:8080")
    client = GenerationService._create_provider_registry().get_client(make_config(PromptFormat.CHAT, gcd=False))
    assert isinstance(client, LlamaServerClient) and client._stream_tokens is True


# --- engine: delta events reach the SSE stream, not the record ---------------------------------------


def test_engine_relays_deltas_without_adding_them_to_the_trace() -> None:
    from m6_generation_stream_test import ScriptedClient, make_engine, record_of, request, run
    from uml_generator.domains.contracts.generation import DeltaEvent, ThinkingStep
    from uml_generator.domains.inference import GenerationStreamEvent

    class DeltaClient(ScriptedClient):
        def stream_generate(self, config, req):
            yield GenerationStreamEvent(type="delta", data={"channel": "thinking", "content": "hm"})
            yield GenerationStreamEvent(type="delta", data={"channel": "output", "content": "```plant"})
            yield from super().stream_generate(config, req)

    events = run(make_engine(DeltaClient()), request())
    deltas = [e for e in events if isinstance(e, DeltaEvent)]
    assert [(d.data.channel, d.data.content) for d in deltas] == [("thinking", "hm"), ("output", "```plant")]
    record = record_of(events)
    assert record.trace == [ThinkingStep(content="thinking about run one")]
    assert record.timings.time_to_first_token_ms is not None
