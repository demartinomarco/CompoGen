"""Tests of the dynamic model catalog (PLAN §3.6): overlay file, discovery with a mocked /v1/models,
exclusion, embedding detection, unverified defaults, TTL cache, offline fallback, defaults, providers."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from uml_generator.api import catalog as api_catalog
from uml_generator.domains import capabilities
from uml_generator.domains.capabilities import (
    CatalogProvider,
    CatalogSource,
    ModelRole,
    ModelsFileError,
    build_catalog,
    default_models_path,
    discover_catalog,
    fetch_endpoint_models,
    load_overlay,
    parse_overlay,
)
from uml_generator.domains.constraints import resolve_and_validate
from uml_generator.domains.contracts.common import CalibrationStatus
from uml_generator.domains.contracts.generation import GenerationRequest
from uml_generator.domains.models import ModelHost, PromptFormat

BACKEND = Path(__file__).resolve().parents[1]
PACKAGED = BACKEND / "src" / "uml_generator" / "data" / "models.json"
ENDPOINT = {"LLAMA_CPP_BASE_URL": "http://llm.test:8080", "LLAMA_CPP_API_KEY": "secret-token"}

# A trimmed copy of what the owner's llama-swap returns (ids and metadata shape as served).
LIVE_LIKE = [
    {"id": "clef-flash", "architecture": {"output_modalities": ["decisions"]}, "capabilities": {"decisions": True}},
    {"id": "embeddinggemma-2", "name": "Embedding Gemma 2 (BF16)", "capabilities": {"embeddings": True},
     "context_length": 8192},
    {"id": "gemma4-12b-it", "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}},
    {"id": "glm-ocr", "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}},
    {"id": "granite-speech-2b", "architecture": {"input_modalities": ["audio"], "output_modalities": ["text"]}},
    {"id": "inkling-2-mini", "name": "Inkling 2 Mini (Q8_0)",
     "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}},
    {"id": "omnivoice", "architecture": {"input_modalities": ["text"], "output_modalities": ["audio"]}},
    {"id": "qwen3-asr", "architecture": {"input_modalities": ["audio"], "output_modalities": ["text"]}},
    {"id": "qwen3-tts", "architecture": {"input_modalities": ["text"], "output_modalities": ["audio"]}},
    {"id": "qwen3.5-9b", "name": "Qwen3.5 9B (Q8_0)", "context_length": 262144},
    {"id": "qwen3.8-flash-next", "name": "Qwen3.8 Flash Next", "context_length": 262144},
    {"id": "some-new-embed-model", "name": "New embedder"},
]


def overlay_dict(**overrides) -> dict:
    data = {
        "defaults": {"generation_model": "qwen3.5-9b", "judge_model": "qwen3.5-9b",
                     "embedding_model": "embeddinggemma-2"},
        "discovery": {"ttl_seconds": 300, "embedding_patterns": ["*embed*"],
                      "exclude_patterns": ["*asr*", "*tts*", "*ocr*", "clef-*"]},
        "models": [
            {"model": "qwen3.5-9b", "group": "qwen", "name": "Qwen 3.5 9B", "supports_thinking": True,
             "supports_tools": True, "prompt_formats": ["chat", "text"], "context_size": 262144,
             "thinking_off_alias": "qwen3.5-9b:instant"},
            {"model": "gemma4-31b-it", "group": "gemma", "name": "Gemma 4 31B"},
            {"model": "embeddinggemma-2", "group": "gemma", "name": "EmbeddingGemma 2", "embedding": True},
            {"model": "gpt-x", "model_host": "openai", "group": "openai", "name": "GPT X",
             "prompt_formats": ["chat"]},
            {"model": "gem-x", "model_host": "gemini", "group": "gemini", "name": "Gemini X"},
            {"model": "mis-x", "model_host": "mistral", "group": "mistral", "name": "Mistral X"},
        ],
        "families": [
            {"pattern": "qwen3.8-*", "group": "qwen", "supports_thinking": True, "supports_tools": True},
            {"pattern": "QWEN3.*", "group": "qwen-generic"},
        ],
    }
    data.update(overrides)
    return data


def models_by_id(catalog) -> dict:
    return {m.model: m for m in catalog.models}


# --- the shipped overlay ------------------------------------------------------------------------------


def test_shipped_overlay_is_valid_and_resolvable() -> None:
    assert (BACKEND / "resources" / "models.json").resolve() == PACKAGED.resolve()
    overlay = load_overlay(PACKAGED)
    assert overlay.defaults.generation_model == "qwen3.5-9b"
    assert overlay.defaults.judge_model == "qwen3.5-9b"
    assert overlay.defaults.embedding_model == "embeddinggemma-2"
    ids = {m.model for m in overlay.models}
    assert {"qwen3.5-9b", "embeddinggemma-2", "gemma4-31b-it", "qwen3.6-27b"} <= ids
    # ICSA GGUF names are not served by the endpoint and stay out of the overlay (the replication CLI
    # has its own hard-coded names).
    assert not {"Qwen3-8B-Q4_K_M", "Qwen3-Embedding-4B-Q8_0", "gemma-4-31B-it-Q4_K_M"} & ids
    qwen = overlay.exact(ModelHost.LLAMACPP, "qwen3.5-9b")
    assert qwen.supports_thinking and qwen.supports_tools and qwen.supports_gcd and not qwen.unverified


def test_default_models_path_lookup(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(capabilities.MODELS_PATH_ENV, str(tmp_path / "x.json"))
    assert default_models_path() == tmp_path / "x.json"
    monkeypatch.delenv(capabilities.MODELS_PATH_ENV)
    monkeypatch.chdir(tmp_path)  # no ./resources/models.json: the packaged copy
    assert default_models_path().resolve() == PACKAGED.resolve()


def test_git_symlink_stub_is_skipped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Without symlink support (Windows, core.symlinks=false) git checks the link out as a text file
    # holding the target path; the lookup must fall through to the packaged copy.
    (tmp_path / "resources").mkdir()
    (tmp_path / "resources" / "models.json").write_text("../src/uml_generator/data/models.json", encoding="utf-8")
    monkeypatch.delenv(capabilities.MODELS_PATH_ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    assert default_models_path().resolve() == PACKAGED.resolve()
    real = tmp_path / "resources" / "models.json"
    real.write_text(json.dumps(overlay_dict()), encoding="utf-8")
    assert default_models_path() == Path.cwd() / "resources" / "models.json"


def test_missing_models_file_is_a_clear_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(capabilities.MODELS_PATH_ENV, str(tmp_path / "missing.json"))
    with pytest.raises(ModelsFileError, match="COMPOGEN_MODELS_PATH"):
        load_overlay()
    from uml_generator.services.api.app import app

    response = TestClient(app).get("/v1/capabilities")
    assert response.status_code == 503
    assert "not found" in response.json()["detail"]


@pytest.mark.parametrize(
    "entry, message",
    [
        ({"model_host": "openai", "supports_gcd": True}, "supports_gcd"),
        ({"prompt_formats": ["json"]}, "prompt_formats"),
        ({"context_size": "8k"}, "context_size"),
        ({"supports_tools": "yes"}, "supports_tools"),
    ],
)
def test_invalid_overlay_entries_are_rejected(tmp_path: Path, entry: dict, message: str) -> None:
    path = tmp_path / "models.json"
    data = overlay_dict(models=[{"model": "m", "group": "g", "name": "N", **entry}])
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ModelsFileError, match=message):
        load_overlay(path)


def test_legacy_list_format_still_parses() -> None:
    overlay = parse_overlay([{"location": "local", "model_host": "llamacpp", "group": "g", "name": "N", "model": "m"}])
    assert overlay.models[0].model == "m"


# --- discovery ---------------------------------------------------------------------------------------


def test_discovery_classifies_the_endpoint_models() -> None:
    catalog = build_catalog(parse_overlay(overlay_dict()), LIVE_LIKE, environ={})
    models = models_by_id(catalog)

    # exclusion: by pattern (ocr, asr, tts, clef) and by endpoint metadata (audio in / audio out)
    assert set(catalog.status.excluded_models) == {
        "clef-flash", "glm-ocr", "granite-speech-2b", "omnivoice", "qwen3-asr", "qwen3-tts",
    }
    assert catalog.status.source == CatalogSource.ENDPOINT and catalog.status.endpoint_reachable

    # exact overlay match
    qwen = models["qwen3.5-9b"]
    assert qwen.supports_thinking and qwen.supports_tools and not qwen.unverified and qwen.available
    assert qwen.thinking_off_alias == "qwen3.5-9b:instant" and qwen.name == "Qwen 3.5 9B"

    # glob match (first match wins), endpoint display name and context length, unverified
    flash = models["qwen3.8-flash-next"]
    assert flash.group == "qwen" and flash.supports_thinking and flash.unverified
    assert flash.name == "Qwen3.8 Flash Next" and flash.context_size == 262144

    # unknown model: conservative defaults
    inkling = models["inkling-2-mini"]
    assert inkling.unverified and not inkling.supports_thinking and not inkling.supports_tools
    assert inkling.prompt_formats == [PromptFormat.CHAT] and inkling.supports_gcd
    assert inkling.group == "inkling" and inkling.name == "Inkling 2 Mini (Q8_0)"

    # embedding detection: overlay flag, and *embed* for unknown ids
    assert models["embeddinggemma-2"].embedding and models["embeddinggemma-2"].context_size == 8192
    new_embed = models["some-new-embed-model"]
    assert new_embed.embedding and new_embed.unverified and new_embed.prompt_formats == []
    assert not new_embed.supports_gcd
    assert {m.model for m in catalog.embedding_models()} == {"embeddinggemma-2", "some-new-embed-model"}

    # overlay entries the endpoint does not serve are not listed
    assert "gemma4-31b-it" not in models
    # no provider keys: no API models
    assert all(m.model_host == ModelHost.LLAMACPP for m in catalog.models)


def test_case_insensitive_glob() -> None:
    catalog = build_catalog(parse_overlay(overlay_dict()), [{"id": "qwen3.6-27b"}], environ={})
    assert models_by_id(catalog)["qwen3.6-27b"].group == "qwen-generic"


def test_embedding_model_matched_by_a_generation_family() -> None:
    model = models_by_id(build_catalog(parse_overlay(overlay_dict()), [{"id": "qwen3.8-embed"}], environ={}))
    entry = model["qwen3.8-embed"]
    assert entry.embedding and entry.prompt_formats == [] and not entry.supports_gcd
    assert not entry.supports_thinking and not entry.supports_tools and entry.unverified


@pytest.mark.parametrize("meta", [{"architecture": "text"}, {"capabilities": ["embeddings"]}, {"meta": "x"},
                                  {"architecture": {"input_modalities": "text"}}])
def test_malformed_endpoint_metadata_is_ignored(meta: dict) -> None:
    served = [{"id": "qwen3.5-9b", **meta}, {"id": "odd-model", **meta}]
    catalog = discover_catalog(parse_overlay(overlay_dict()), environ=ENDPOINT, fetcher=lambda *_: served)
    assert catalog.status.source == CatalogSource.ENDPOINT
    assert set(models_by_id(catalog)) == {"qwen3.5-9b", "odd-model"}


def test_unusable_discovered_entries_fall_back_to_the_overlay() -> None:
    # A family the discovered id can't satisfy (GCD on an API host) must not break the catalog.
    data = overlay_dict(families=[{"pattern": "odd-*", "model_host": "openai", "supports_gcd": True}])
    catalog = discover_catalog(parse_overlay(data), environ=ENDPOINT, fetcher=lambda *_: [{"id": "odd-1"}])
    assert catalog.status.source == CatalogSource.OVERLAY and "unusable" in catalog.status.message
    assert not any(m.available for m in catalog.models)


def test_api_providers_listed_only_with_a_key() -> None:
    overlay = parse_overlay(overlay_dict())
    hosts = lambda env: {m.model_host for m in build_catalog(overlay, LIVE_LIKE, environ=env).models}  # noqa: E731
    assert hosts({}) == {ModelHost.LLAMACPP}
    assert hosts({"OPENAI_API_KEY": "", "GEMINI_API_KEY": ""}) == {ModelHost.LLAMACPP}
    assert hosts({"OPENAI_API_KEY": "k"}) == {ModelHost.LLAMACPP, ModelHost.OPENAI}
    assert hosts({"GOOGLE_API_KEY": "k", "MISTRAL_API_KEY": "k"}) == {
        ModelHost.LLAMACPP, ModelHost.GEMINI, ModelHost.MISTRAL,
    }
    gpt = models_by_id(build_catalog(overlay, None, environ={"OPENAI_API_KEY": "k"}))["gpt-x"]
    assert gpt.location.value == "remote" and gpt.available and not gpt.supports_gcd


def test_offline_fallback_uses_static_entries_unavailable() -> None:
    def failing(_url, _key):
        raise RuntimeError("model discovery failed: ConnectionError")

    catalog = discover_catalog(parse_overlay(overlay_dict()), environ=ENDPOINT, fetcher=failing)
    assert catalog.status.source == CatalogSource.OVERLAY
    assert catalog.status.endpoint_configured and catalog.status.endpoint_reachable is False
    assert "unreachable" in catalog.status.message
    assert {m.model for m in catalog.models} == {"qwen3.5-9b", "gemma4-31b-it", "embeddinggemma-2"}
    assert not any(m.available for m in catalog.models)
    # the default keeps its configured value but is reported unavailable
    assert catalog.defaults.generation.model == "qwen3.5-9b"
    assert not catalog.defaults.generation.available and catalog.defaults.generation.message


def test_no_endpoint_configured() -> None:
    catalog = discover_catalog(parse_overlay(overlay_dict()), environ={}, fetcher=lambda *_: pytest.fail())
    assert not catalog.status.endpoint_configured and catalog.status.source == CatalogSource.OVERLAY
    assert "LLAMA_CPP_BASE_URL" in catalog.status.message


def test_discovery_can_be_disabled() -> None:
    env = {**ENDPOINT, capabilities.MODEL_DISCOVERY_ENV: "off"}
    catalog = discover_catalog(parse_overlay(overlay_dict()), environ=env, fetcher=lambda *_: pytest.fail())
    assert catalog.status.source == CatalogSource.OVERLAY and catalog.status.endpoint_reachable is None


class FakeResponse:
    def __init__(self, status: int, payload) -> None:
        self.status_code, self._payload = status, payload

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, response) -> None:
        self.response, self.calls = response, []

    def get(self, url, headers, timeout):
        self.calls.append((url, headers))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.mark.parametrize("base_url", ["http://llm.test:8080", "http://llm.test:8080/v1/"])
def test_fetch_endpoint_models_normalizes_the_url(base_url: str) -> None:
    session = FakeSession(FakeResponse(200, {"data": [{"id": "a"}, "junk"]}))
    assert fetch_endpoint_models(base_url, "tok", session=session) == [{"id": "a"}]
    assert session.calls == [("http://llm.test:8080/v1/models", {"Authorization": "Bearer tok"})]


@pytest.mark.parametrize("response", [FakeResponse(401, {}), FakeResponse(200, {"x": 1}),
                                      ConnectionError("http://llm.test:8080 secret-token")])
def test_fetch_errors_do_not_leak_the_url_or_token(response) -> None:
    with pytest.raises(RuntimeError) as info:
        fetch_endpoint_models("http://llm.test:8080", "secret-token", session=FakeSession(response))
    assert "llm.test" not in str(info.value) and "secret-token" not in str(info.value)


# --- TTL cache ---------------------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def write_overlay(tmp_path: Path, **overrides) -> Path:
    path = tmp_path / "models.json"
    path.write_text(json.dumps(overlay_dict(**overrides)), encoding="utf-8")
    return path


@pytest.mark.parametrize("background", [False, True])
def test_ttl_cache(tmp_path: Path, background: bool) -> None:
    served = [[{"id": "qwen3.5-9b"}]]
    calls = []

    def fetcher(_url, _key):
        calls.append(1)
        return served[0]

    clock = Clock()
    provider = CatalogProvider(write_overlay(tmp_path), environ=ENDPOINT, fetcher=fetcher, clock=clock,
                               background_refresh=background)
    first = provider.get()
    assert [m.model for m in first.models] == ["qwen3.5-9b"] and len(calls) == 1

    served[0] = [{"id": "qwen3.5-9b"}, {"id": "gemma4-31b-it"}]
    clock.now = 299
    assert provider.get() is first and len(calls) == 1  # still fresh

    clock.now = 301  # stale
    refreshed = provider.get()
    if background:
        assert refreshed is first  # stale-while-revalidate
        provider.wait_for_refresh(5)
        refreshed = provider.get()
    assert len(calls) == 2
    assert {m.model for m in refreshed.models} == {"qwen3.5-9b", "gemma4-31b-it"}


def test_ttl_from_env_and_failure_retry(tmp_path: Path) -> None:
    calls = []

    def fetcher(_url, _key):
        calls.append(1)
        raise RuntimeError("model discovery failed: Timeout")

    clock = Clock()
    env = {**ENDPOINT, capabilities.MODELS_TTL_ENV: "1000"}
    provider = CatalogProvider(write_overlay(tmp_path), environ=env, fetcher=fetcher, clock=clock,
                               background_refresh=False)
    assert provider.get().status.ttl_seconds == 1000
    clock.now = capabilities.FAILURE_TTL_SECONDS + 1  # failures are retried sooner than the TTL
    provider.get()
    assert len(calls) == 2


def test_failed_background_refresh_backs_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    clock = Clock()
    provider = CatalogProvider(write_overlay(tmp_path), environ=ENDPOINT, fetcher=lambda *_: [{"id": "qwen3.5-9b"}],
                               clock=clock, background_refresh=True)
    first = provider.get()

    def broken(_overlay, **_kwargs):
        calls.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(capabilities, "discover_catalog", broken)
    clock.now = 301
    for _ in range(5):
        assert provider.get() is first  # keeps serving the cached catalog
        provider.wait_for_refresh(5)
    assert len(calls) == 1  # no refresh storm: retried after FAILURE_TTL_SECONDS
    clock.now += capabilities.FAILURE_TTL_SECONDS + 1
    provider.get()
    provider.wait_for_refresh(5)
    assert len(calls) == 2


def test_overlay_change_invalidates_the_cache(tmp_path: Path) -> None:
    path = write_overlay(tmp_path)
    provider = CatalogProvider(path, environ=ENDPOINT, fetcher=lambda *_: [{"id": "qwen3.5-9b"}],
                               clock=Clock(), background_refresh=False)
    assert provider.get().find("llamacpp", "qwen3.5-9b").name == "Qwen 3.5 9B"
    data = overlay_dict()
    data["models"][0]["name"] = "Renamed"
    path.write_text(json.dumps(data), encoding="utf-8")
    os.utime(path, ns=(1, 1))
    assert provider.get().find("llamacpp", "qwen3.5-9b").name == "Renamed"


# --- defaults ----------------------------------------------------------------------------------------


def test_defaults_resolved_and_provisional() -> None:
    catalog = build_catalog(parse_overlay(overlay_dict()), LIVE_LIKE, environ={})
    d = catalog.defaults
    assert (d.generation.model, d.judge.model, d.embedding.model) == ("qwen3.5-9b", "qwen3.5-9b", "embeddinggemma-2")
    assert not any(x.fallback for x in (d.generation, d.judge, d.embedding))
    assert d.generation.source == "models.json" and d.generation.available
    assert d.generation.calibration_status == CalibrationStatus.NOT_APPLICABLE
    # M3 recalibrated the default judge and embedding model for the llamacpp-gguf backend
    assert d.judge.calibration_status == CalibrationStatus.CALIBRATED
    assert d.embedding.calibration_status == CalibrationStatus.CALIBRATED
    assert d.embedding.provisional_metrics == []


def test_default_falls_back_when_not_served() -> None:
    served = [{"id": "inkling-2-mini"}, {"id": "gemma4-31b-it"}, {"id": "nemotron-embed"}]
    catalog = build_catalog(parse_overlay(overlay_dict()), served, environ={})
    gen, emb = catalog.defaults.generation, catalog.defaults.embedding
    # verified models are preferred over unverified ones
    assert gen.model == "gemma4-31b-it" and gen.fallback and gen.requested == "qwen3.5-9b"
    assert "not served" in gen.message and "gemma4-31b-it" in gen.message
    assert emb.model == "nemotron-embed" and emb.fallback


def test_defaults_from_env() -> None:
    env = {"DEFAULT_GENERATION_MODEL": "gemma4-12b-it", "DEFAULT_EMBEDDING_MODEL": "qwen3.5-9b"}
    catalog = build_catalog(parse_overlay(overlay_dict()), LIVE_LIKE, environ=env)
    gen, emb = catalog.defaults.generation, catalog.defaults.embedding
    assert gen.model == "gemma4-12b-it" and gen.source == "env" and not gen.fallback
    # an incompatible default (a chat model as embedder) falls back to a compatible one
    assert emb.model == "embeddinggemma-2" and emb.fallback
    assert capabilities.configured_default("judge", path=PACKAGED, environ={"DEFAULT_JUDGE_MODEL": "x"}) == "x"
    assert capabilities.configured_default("judge", path=PACKAGED, environ={}) == "qwen3.5-9b"


# --- users of the catalog ----------------------------------------------------------------------------


def test_constraints_use_the_dynamic_catalog() -> None:
    catalog = build_catalog(parse_overlay(overlay_dict()), LIVE_LIKE, environ={})

    def violations(model: str, **prompting) -> set[str]:
        request = GenerationRequest.model_validate(
            {"specification": "x", "model": {"host": "llamacpp", "model": model}, "prompting": prompting}
        )
        return {i.rule for i in resolve_and_validate(request, catalog)[1] if hasattr(i, "rule") and type(i).__name__ == "Violation"}

    assert violations("qwen3.5-9b", cot={"enabled": True}) == set()
    assert violations("inkling-2-mini", cot={"enabled": True}) == {"cot_requires_thinking"}
    assert violations("inkling-2-mini", gcd=True) == set()
    assert violations("embeddinggemma-2") >= {"model_can_generate"}
    assert violations("qwen3-asr") == {"model_known"}  # excluded
    assert violations("gemma4-31b-it") == {"model_known"}  # in the overlay, not served


def test_services_capabilities_and_metrics_use_the_catalog(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from uml_generator.services.api.app import app as api_app
    from uml_generator.services.evaluation.app import app as evaluation_app

    capabilities.set_catalog_provider(CatalogProvider(
        write_overlay(tmp_path), environ={**ENDPOINT, "OPENAI_API_KEY": "k"},
        fetcher=lambda *_: LIVE_LIKE, background_refresh=False,
    ))
    body = TestClient(api_app).get("/v1/capabilities").json()
    ids = {m["model"] for m in body["models"]}
    assert "inkling-2-mini" in ids and "qwen3-tts" not in ids and "gpt-x" in ids and "gem-x" not in ids
    assert body["defaults"]["judge"]["calibration_status"] == "calibrated"  # M3 recalibration
    assert body["catalog_status"]["source"] == "endpoint"
    assert next(m for m in body["models"] if m["model"] == "inkling-2-mini")["unverified"] is True

    metrics = TestClient(evaluation_app).get("/v1/metrics").json()
    status = {m["id"]: m["calibration_status"] for m in metrics["metrics"]}
    assert metrics["judge_model"] == "qwen3.5-9b" and metrics["embedding_model"] == "embeddinggemma-2"
    assert status["llm_judge_spec"] == status["embedding_reference"] == status["graph_similarity"] == "calibrated"
    assert status["codebleu"] == "calibrated" and status["syntax"] == "not_applicable"
    assert any(c["id"] == "icsa2027-embedding" and c["backend"] == "st-hf" for c in metrics["calibrations"])

    models = api_catalog.load_available_models()
    assert {m["model"] for m in models} == {m.model for m in capabilities.get_catalog().generation_models()}
    assert not any(m["embedding"] for m in models)


def test_legacy_api_listing_of_the_overlay_file() -> None:
    generation = api_catalog.load_available_models(PACKAGED)
    embedding = api_catalog.load_embedding_models(PACKAGED)
    assert generation and embedding
    assert not any(m["embedding"] for m in generation) and all(m["embedding"] for m in embedding)
    assert not any(m["available"] for m in generation + embedding)  # static view: not checked


# --- optional live check -----------------------------------------------------------------------------


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("COMPOGEN_LIVE_TESTS") != "1", reason="set COMPOGEN_LIVE_TESTS=1")
def test_live_catalog_against_the_endpoint() -> None:
    from uml_generator.env import load_project_env

    load_project_env()
    if not os.environ.get("LLAMA_CPP_BASE_URL"):
        pytest.skip("LLAMA_CPP_BASE_URL is not set")
    catalog = discover_catalog(load_overlay(PACKAGED), environ={**os.environ, capabilities.MODEL_DISCOVERY_ENV: "1"})
    assert catalog.status.source == CatalogSource.ENDPOINT, catalog.status.message
    assert catalog.defaults.generation.model == "qwen3.5-9b" and not catalog.defaults.generation.fallback
    assert catalog.defaults.embedding.model == "embeddinggemma-2" and not catalog.defaults.embedding.fallback
    assert catalog.defaults.judge.calibration_status == CalibrationStatus.CALIBRATED
    shown = {m.model for m in catalog.models}
    assert not any(x in shown for x in ("qwen3-asr", "qwen3-tts", "clef-flash"))
    for model in catalog.models:
        print(f"{model.model}: embedding={model.embedding} unverified={model.unverified}")
    print("excluded:", ", ".join(catalog.status.excluded_models))


def test_generation_service_fills_the_default_agentic_embedding_model() -> None:
    from uml_generator.api.generation_service import GenerationService
    from uml_generator.domains.models import AgenticConfig, AgenticMode, ModelConfig, TaskType

    seen = []

    class Executor:
        def stream(self, config):
            seen.append(config)
            return iter(())

    catalog = build_catalog(parse_overlay(overlay_dict()), LIVE_LIKE, environ={})
    service = GenerationService(text_executor=Executor(), chat_executor=Executor(), provider_registry=None,
                                catalog=lambda: catalog)
    base = dict(task_type=TaskType.GENERATION, prompt_format=PromptFormat.CHAT, model_host=ModelHost.LLAMACPP,
                model="qwen3.5-9b", few_shot_k=0, grammar_prompting=False, dataset_item="d/i", seed=1)
    plain = ModelConfig(**base)
    agentic = ModelConfig(**base, agentic=AgenticConfig(mode=list(AgenticMode)[-1]))
    explicit = ModelConfig(**base, agentic=AgenticConfig(mode=list(AgenticMode)[-1], embedding_model="x"))
    for config in (plain, agentic, explicit):
        list(service.stream_generate(config))
    assert seen[0] is plain
    assert seen[1].agentic.embedding_model == "embeddinggemma-2"
    assert seen[2].agentic.embedding_model == "x"
