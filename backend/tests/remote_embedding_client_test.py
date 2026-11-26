"""Tests of RemoteEmbeddingClient and the embedding vector cache (no network)."""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest
import torch

from uml_generator.domains.models import (
    Experiment,
    ModelConfig,
    ModelHost,
    PromptFormat,
    TaskType,
)
from uml_generator.evalutation.code_embedding import TextEmbedder
from uml_generator.evalutation.embedding_cache import EmbeddingVectorCache
from uml_generator.inference.clients.remote_embedding_client import (
    DEFAULT_QUERY_INSTRUCTION,
    RemoteEmbeddingClient,
)

VECTORS = {
    "alpha": [1.0, 0.0, 0.0],
    "beta": [0.0, 2.0, 0.0],
    "gamma": [3.0, 4.0, 0.0],
}


class FakeResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self) -> dict:
        return self._payload


class FakeSession:
    """Records the requests and answers like llama-server's /v1/embeddings."""

    def __init__(self, status_code: int = 200) -> None:
        self.requests: list[dict] = []
        self.status_code = status_code

    def post(self, url, json, headers, timeout):
        self.requests.append({"url": url, "json": json, "headers": headers})
        data = [
            {"index": i, "embedding": VECTORS.get(text, [float(len(text)), 1.0, 1.0])}
            for i, text in enumerate(json["input"])
        ]
        # the endpoint does not have to keep the order; the client sorts by index
        return FakeResponse(self.status_code, {"data": list(reversed(data)), "model": json["model"]})


def make_client(session: FakeSession, model: str = "embeddinggemma-2", **kwargs) -> RemoteEmbeddingClient:
    return RemoteEmbeddingClient(
        model,
        base_url="http://llm:8080",
        api_key="secret-token",
        session=session,
        cache=EmbeddingVectorCache(),
        **kwargs,
    )


def test_implements_the_text_embedder_interface() -> None:
    assert isinstance(make_client(FakeSession()), TextEmbedder)


def test_request_format_and_url_normalisation() -> None:
    session = FakeSession()
    client = make_client(session)

    vectors = client.encode(["alpha", "beta"])

    assert vectors.shape == (2, 3)
    np.testing.assert_allclose(vectors[1], VECTORS["beta"])
    (request,) = session.requests
    assert request["url"] == "http://llm:8080/v1/embeddings"
    assert request["json"]["model"] == "embeddinggemma-2"
    assert request["json"]["input"] == ["alpha", "beta"]
    assert request["headers"]["Authorization"] == "Bearer secret-token"


def test_single_text_returns_a_vector_and_tensors_on_request() -> None:
    client = make_client(FakeSession())

    assert client.encode("alpha").shape == (3,)
    tensor = client.encode(["alpha", "gamma"], convert_to_tensor=True, normalize_embeddings=True)
    assert isinstance(tensor, torch.Tensor)
    assert torch.allclose(tensor.norm(dim=1), torch.ones(2))


def test_vectors_are_cached_by_model_and_text() -> None:
    session = FakeSession()
    client = make_client(session)

    client.encode(["alpha", "beta"])
    client.encode(["beta", "alpha", "gamma", "gamma"])

    assert [r["json"]["input"] for r in session.requests] == [["alpha", "beta"], ["gamma"]]


def test_cache_key_includes_the_endpoint_but_not_the_token() -> None:
    cache = EmbeddingVectorCache()
    sessions = [FakeSession(), FakeSession(), FakeSession()]
    clients = [
        RemoteEmbeddingClient("m", base_url=url, api_key=key, session=session, cache=cache)
        for url, key, session in zip(
            ("http://llm:8080/v1", "https://LLM:8080/", "http://other:8080"),
            ("token-a", "token-b", "token-a"),
            sessions,
        )
    ]
    assert clients[0].cache_key == clients[1].cache_key == "llm:8080/v1|m"
    assert clients[2].cache_key == "other:8080/v1|m"
    assert "token" not in clients[0].cache_key

    for client in clients:
        client.encode("alpha")

    # same endpoint (scheme, case and /v1 normalised): shared; other endpoint: separate entry
    assert [len(s.requests) for s in sessions] == [1, 0, 1]


def test_endpoint_identity_drops_credentials_and_query() -> None:
    from uml_generator.env import endpoint_identity

    assert endpoint_identity("http://user:pw@Host.example/llm/?k=v") == "host.example/llm/v1"
    assert endpoint_identity("http://host") == "host/v1"


def test_batches_requests() -> None:
    session = FakeSession()
    client = make_client(session, batch_size=2)

    client.encode(["a", "bb", "ccc", "dddd", "eeeee"])

    assert [len(r["json"]["input"]) for r in session.requests] == [2, 2, 1]


def test_similarity_is_cosine() -> None:
    client = make_client(FakeSession())

    assert client.similarity("alpha", "beta") == pytest.approx(0.0)
    assert client.similarity("alpha", "gamma") == pytest.approx(0.6)


def test_compute_embedding_matrix_embeds_only_the_diagram() -> None:
    session = FakeSession()
    client = make_client(session)
    config = ModelConfig(
        task_type=TaskType.GENERATION,
        prompt_format=PromptFormat.CHAT,
        model_host=ModelHost.LLAMACPP,
        model="m",
        few_shot_k=0,
        grammar_prompting=False,
        dataset_item="d/i",
        seed=1,
    )
    output = "Here it is:\n```plantuml\n@startuml\n[A] -- I_I\n@enduml\n```\nDone."
    experiment = Experiment(
        run_id="r", group_id="g", generated_diagram=output, date=datetime.now(), model_config=config
    )

    matrix = client.compute_embedding_matrix([experiment], references=["alpha", "gamma"])

    assert len(matrix) == 2 and len(matrix[0]) == 1
    sent = [text for r in session.requests for text in r["json"]["input"]]
    assert "@startuml\n[A] -- I_I\n@enduml" in sent
    assert all("Done." not in text for text in sent)


def test_query_instruction_for_qwen3_embedding() -> None:
    session = FakeSession()
    client = make_client(session, model="Qwen3-Embedding-4B-Q8_0")

    client.embed_query("parking system")
    client.encode("parking system")

    sent = [r["json"]["input"][0] for r in session.requests]
    assert sent == [
        f"Instruct: {DEFAULT_QUERY_INSTRUCTION}\nQuery:parking system",
        "parking system",  # documents (and the ICSA metrics) are sent without a prompt
    ]


def test_no_query_instruction_for_other_models() -> None:
    session = FakeSession()
    make_client(session).embed_query("parking system")

    assert session.requests[0]["json"]["input"] == ["parking system"]


def test_http_errors_are_raised() -> None:
    with pytest.raises(RuntimeError, match="HTTP 401"):
        make_client(FakeSession(status_code=401)).encode("alpha")


def test_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLAMA_CPP_BASE_URL", raising=False)
    with pytest.raises(ValueError, match="LLAMA_CPP_BASE_URL"):
        RemoteEmbeddingClient.from_env("m")

    monkeypatch.setenv("LLAMA_CPP_BASE_URL", "http://llm:8080/v1/")
    monkeypatch.setenv("LLAMA_CPP_API_KEY", "k")
    session = FakeSession()
    client = RemoteEmbeddingClient.from_env("m", session=session, cache=EmbeddingVectorCache())
    client.encode("alpha")

    assert session.requests[0]["url"] == "http://llm:8080/v1/embeddings"
    assert session.requests[0]["headers"]["Authorization"] == "Bearer k"


def test_persistent_vector_cache(tmp_path) -> None:
    path = tmp_path / "cache" / "embeddings.sqlite"
    EmbeddingVectorCache(path).put("m", "text", np.array([1.0, 2.0], dtype=np.float32))

    reopened = EmbeddingVectorCache(path)

    np.testing.assert_array_equal(reopened.get("m", "text"), [1.0, 2.0])
    assert reopened.get("other-model", "text") is None
    assert reopened.get("m", "other text") is None
