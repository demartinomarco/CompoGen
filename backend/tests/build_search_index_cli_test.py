"""The indexer CLI must not leak the embedding endpoint host when the embedder fails."""
from __future__ import annotations

import pytest

from uml_generator.search import embedding
from uml_generator.tools.build_search_index.__main__ import main


def test_embedder_failure_is_redacted_and_exits_non_zero(monkeypatch, tmp_path, capsys, caplog) -> None:
    monkeypatch.setenv("LLAMA_CPP_BASE_URL", "http://secret-llm.internal.example:8123/v1")

    def boom(*_args, **_kwargs):
        raise ConnectionError(
            "HTTPConnectionPool(host='secret-llm.internal.example', port=8123): Max retries exceeded "
            "with url: http://secret-llm.internal.example:8123/v1/embeddings"
        )

    monkeypatch.setattr(embedding.RemoteSearchEmbedder, "from_env", classmethod(boom))
    code = main(["--backend", "memory", "--snapshot", str(tmp_path / "s.json"), "--data-root", str(tmp_path)])
    out = capsys.readouterr()
    text = out.out + out.err + caplog.text
    assert code != 0
    assert "ConnectionError" in text
    assert "secret-llm" not in text
    assert "8123" not in text
