"""Remote-only LLM access (PLAN rule 10, §3.2).

The services must not load model weights or start LLM processes, and must import without the
`[replication]` dependencies (llama-cpp-python, sentence-transformers, transformers, ...).
"""
from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from uml_generator.api.generation_service import GenerationService
from uml_generator.domains.models import ModelHost
from uml_generator.inference.clients.llama_server_client import LlamaServerClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]

REPLICATION_ONLY_MODULES = (
    "llama_cpp",
    "sentence_transformers",
    "transformers",
    "accelerate",
    "bitsandbytes",
)

# Modules the services and the new remote code must import without the replication extra.
REMOTE_MODULES = (
    "uml_generator.api.app",
    "uml_generator.api.generation_service",
    "uml_generator.inference.clients.remote_embedding_client",
    "uml_generator.evalutation.embedding_cache",
    "uml_generator.evalutation.code_embedding",
    "uml_generator.evalutation.graph_similarity_pair",
    "uml_generator.inference.diagram_tools",
    "uml_generator.inference.mcp_tool_provider",
    "uml_generator.services.mcp.tools",
    # the service apps (PLAN M0.6: importable without the replication extra)
    "uml_generator.services.api.app",
    "uml_generator.services.generation.app",
    "uml_generator.services.evaluation.app",
    "uml_generator.services.search.app",
    "uml_generator.services.mcp.app",
)


@pytest.fixture
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Keeps the owner's .env out of the test process."""
    monkeypatch.setenv("COMPOGEN_ENV_FILE", str(BACKEND_ROOT / "tests" / "no-such.env"))
    for variable in (
        "LLAMA_CPP_BASE_URL",
        "LLAMA_CPP_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "MISTRAL_API_KEY",
    ):
        monkeypatch.delenv(variable, raising=False)
    return monkeypatch


def test_remote_modules_import_without_the_replication_dependencies() -> None:
    script = textwrap.dedent(
        f"""
        import importlib, importlib.abc, sys

        BLOCKED = {REPLICATION_ONLY_MODULES!r}

        class Block(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in BLOCKED:
                    raise ImportError(f"{{name}} is not installed (blocked by the test)")
                return None

        sys.meta_path.insert(0, Block())
        for module in {REMOTE_MODULES!r}:
            importlib.import_module(module)
        loaded = sorted(m for m in BLOCKED if m in sys.modules)
        assert not loaded, loaded
        print("ok")
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=BACKEND_ROOT,
        env={"PYTHONPATH": str(BACKEND_ROOT / "src"), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip().endswith("ok")


def test_generation_service_uses_the_remote_endpoint(isolated_env: pytest.MonkeyPatch) -> None:
    isolated_env.setenv("LLAMA_CPP_BASE_URL", "http://llm:8080")
    isolated_env.setenv("LLAMA_CPP_API_KEY", "token")

    service = GenerationService.create_default()

    client = service.provider_registry.llamacpp_client
    assert isinstance(client, LlamaServerClient)
    assert client._server_manager is None  # no local llama-server process
    assert client._model_override is None  # the real model name is sent
    assert client._base_url == "http://llm:8080/v1"
    assert not hasattr(service, "server_manager")
    # API providers without a key are left out instead of failing at start-up
    assert service.registered_hosts() == [ModelHost.LLAMACPP]
    service.close()


def test_generation_service_without_endpoint(isolated_env: pytest.MonkeyPatch) -> None:
    service = GenerationService.create_default()

    assert service.registered_hosts() == []


def test_agentic_tools_of_the_service_default_to_mcp(isolated_env: pytest.MonkeyPatch) -> None:
    from uml_generator.inference.mcp_tool_provider import McpToolProvider

    isolated_env.delenv("AGENTIC_TOOL_BACKEND", raising=False)
    isolated_env.setenv("MCP_SERVICE_URL", "http://mcp:8000/mcp")
    service = GenerationService.create_default()
    provider = service.chat_executor.tool_provider
    assert isinstance(provider, McpToolProvider) and provider.url == "http://mcp:8000/mcp"


EVALUATION_GROUP_MODULES = ("torch", "codebleu", "tree_sitter", "isographs", "sklearn", "scipy", "networkx")


@pytest.mark.parametrize("module", ["uml_generator.services.generation.app", "uml_generator.services.mcp.app"])
def test_generation_and_mcp_apps_need_no_evaluation_group(module: str) -> None:
    """With MCP as the agentic backend, neither image needs the evaluation requirement group (M4)."""
    script = (
        f"import sys, importlib; importlib.import_module({module!r}); "
        f"print(sorted(m for m in {EVALUATION_GROUP_MODULES!r} if m in sys.modules))"
    )
    result = subprocess.run([sys.executable, "-c", script], cwd=BACKEND_ROOT, capture_output=True,
                            text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip().splitlines()[-1] == "[]"


def test_services_refuse_the_inprocess_tool_backend(isolated_env: pytest.MonkeyPatch, caplog) -> None:
    """AGENTIC_TOOL_BACKEND=inprocess compares against the target's own diagram: services fail fast (M4)."""
    from fastapi.testclient import TestClient

    from uml_generator.inference import mcp_tool_provider
    from uml_generator.services.generation import app as generation_app

    isolated_env.setenv("AGENTIC_TOOL_BACKEND", "inprocess")
    with pytest.raises(RuntimeError, match="not allowed in the services"):
        GenerationService.create_default()
    with pytest.raises(RuntimeError, match="not allowed in the services"):
        with TestClient(generation_app.app):  # the startup (lifespan) check
            pass

    # offline CLI runs keep it, with a warning; the in-process tools still embed remotely
    from uml_generator.evalutation.embedding_cache import get_remote_embedding

    isolated_env.setattr(mcp_tool_provider, "_warned_inprocess", False)
    with caplog.at_level("WARNING"):
        provider = mcp_tool_provider.tool_provider_from_env(embedder_factory=get_remote_embedding)
    assert "NOT leak-safe" in caplog.text
    assert provider._tools_by_name["embedding_similarity_check"]._embedder_factory is get_remote_embedding
