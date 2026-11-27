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


def test_lexical_only_build_needs_no_endpoint(monkeypatch, tmp_path, capsys) -> None:
    import json

    monkeypatch.delenv("LLAMA_CPP_BASE_URL", raising=False)
    snapshot = tmp_path / "s.json"
    assert main(["--backend", "memory", "--snapshot", str(snapshot), "--lexical-only"]) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["created"] and out["lexical_only"] and out["version"].endswith("-lex") and out["dims"] == 0
    assert out["dataset_version"].startswith("ds1-") and snapshot.is_file()
