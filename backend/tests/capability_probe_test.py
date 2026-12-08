"""Tests of the live capability probe (``uml_generator.domains.capability_probe``): status
classification, observations (thinking toggle/always, GCD, tools, system, text format, embeddings),
the write-back merge (promotion of verified entries, conservative entries on failure, ``not_chat``
exclusion), target selection with the retry cooldown, env parsing, the atomic overlay write and the
opt-in startup hook. No network: a fake ``requests``-like session and fetcher are injected."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from uml_generator.domains import capability_probe, capabilities
from uml_generator.domains.capability_probe import (
    ProbeResult,
    ProbeStatus,
    apply_results,
    probe_and_update,
    probe_mode,
    probe_model,
    select_targets,
    start_background_probe,
    write_overlay,
)

ENDPOINT = {"LLAMA_CPP_BASE_URL": "http://llm.test:8080", "LLAMA_CPP_API_KEY": "secret-token"}
BASE = "http://llm.test:8080/v1"
FIXED_NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)

OVERLAY = {
    "version": 2,
    "$comment": ["keep me"],
    "defaults": {"generation_model": "qwen3.5-9b", "judge_model": "qwen3.5-9b",
                 "embedding_model": "embeddinggemma-2"},
    "discovery": {"ttl_seconds": 300, "embedding_patterns": ["*embed*"], "exclude_patterns": ["*asr*"]},
    "models": [
        {"model": "qwen3.5-9b", "group": "qwen", "name": "Qwen3.5 9B", "supports_thinking": True,
         "supports_tools": True, "supports_gcd": True, "prompt_formats": ["chat", "text"],
         "context_size": 262144, "notes": "human note"},
        {"model": "stale-entry", "group": "x", "name": "Stale", "supports_thinking": True},
    ],
}

DISCOVERED = [
    {"id": "qwen3.5-9b", "name": "Qwen3.5 9B", "context_length": 262144},
    {"id": "fresh-model", "name": "Fresh Model", "context_length": 131072},
    {"id": "stale-entry", "name": "Stale Entry"},
    {"id": "broken-model", "name": "Broken"},
    {"id": "aligner-tool", "name": "Aligner"},
    {"id": "small-embed", "name": "Small embed", "capabilities": {"embeddings": True}},
]


def catalog_for(overlay: dict = OVERLAY, discovered: list = DISCOVERED):
    return capabilities.build_catalog(capabilities.parse_overlay(overlay), discovered, environ={})


# --- fakes --------------------------------------------------------------------------------------------


def chat_reply(content="ok", *, reasoning="", tool_calls=None, finish="stop", model="served/model"):
    message = {"role": "assistant", "content": content}
    if reasoning:
        message["reasoning_content"] = reasoning
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {"model": model, "choices": [{"message": message, "finish_reason": finish}]}


class FakeResponse:
    def __init__(self, status, payload=None, text=""):
        self.status_code = status
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON body")
        return self._payload


class FakeSession:
    """Routes POSTs to ``handler(url, payload)``; records ``(url, payload, headers)``."""

    def __init__(self, handler):
        self.handler = handler
        self.calls: list[tuple[str, dict, dict]] = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers or {}))
        return self.handler(url, json)


def qwen_like_handler(url, payload):
    """A thinking model: toggleable thinking, GCD ok with thinking off, empty completion with it on."""
    if url.endswith("/embeddings"):
        return FakeResponse(200, {"model": "embed", "data": [{"embedding": [0.1, 0.2, 0.3]}]})
    if url.endswith("/chat/completions"):
        return qwen_like_chat_handler(payload)
    if url.endswith("/completions"):
        return FakeResponse(200, {"choices": [{"text": " Paris."}]})
    raise AssertionError(f"unexpected endpoint: {url}")


def qwen_like_chat_handler(payload):
    messages = payload.get("messages") or []
    kwargs = payload.get("chat_template_kwargs") or {}
    if "grammar" in payload:
        if kwargs.get("enable_thinking") is False:
            return FakeResponse(200, chat_reply("ok"))
        return FakeResponse(200, chat_reply("", reasoning="hmm"))
    if messages and messages[0].get("role") == "system":
        return FakeResponse(200, chat_reply("ZebrafishOk"))
    if payload.get("tools"):
        return FakeResponse(200, chat_reply("", finish="tool_calls", tool_calls=[
            {"id": "c1", "type": "function",
             "function": {"name": "get_weather", "arguments": '{"city": "Paris"}'}}]))
    if "enable_thinking" in kwargs:
        reasoning = "rays scatter" if kwargs["enable_thinking"] else ""
        return FakeResponse(200, chat_reply("Shorter answer.", reasoning=reasoning))
    return FakeResponse(200, chat_reply("ok"))


# --- probe_model ---------------------------------------------------------------------------------------


def test_verified_model_observes_every_capability():
    session = FakeSession(qwen_like_handler)
    result = probe_model("fresh-model", base_url=BASE, api_key="secret-token", session=session,
                         context_size=131072, now=FIXED_NOW)
    assert result.status == ProbeStatus.VERIFIED
    assert result.served_by == "served/model"
    assert result.context_size == 131072
    observed = result.observed
    assert observed["system"] is True
    assert observed["tools"] is True
    assert observed["thinking"] == "toggle"
    assert observed["gcd"] is True
    assert observed["gcd_off"] == "ok"
    assert observed["text_format"] is True
    # The wire format mirrors the inference client, the key is sent, the URL is the API root.
    urls = {url for url, _, _ in session.calls}
    assert urls == {f"{BASE}/chat/completions", f"{BASE}/completions"}
    assert all(headers.get("Authorization") == "Bearer secret-token" for _, _, headers in session.calls)


def test_always_on_thinking_is_detected():
    def handler(url, payload):
        kwargs = (payload.get("chat_template_kwargs") or {})
        if "enable_thinking" in kwargs:  # reasoning either way: the flag suppresses nothing
            return FakeResponse(200, chat_reply("answer", reasoning="always thinking"))
        return FakeResponse(200, chat_reply("ok"))

    result = probe_model("inkling-like", base_url=BASE, session=FakeSession(handler))
    assert result.observed["thinking"] == "always"


def test_gcd_server_error_is_a_conclusive_failure():
    def handler(url, payload):
        if "grammar" in payload:
            return FakeResponse(500, {"error": {"code": 500, "message":
                "The model produced output that does not match the expected peg-native format"}})
        if "enable_thinking" in (payload.get("chat_template_kwargs") or {}):
            return FakeResponse(200, chat_reply("answer"))
        return FakeResponse(200, chat_reply("ok"))

    result = probe_model("gcd-broken", base_url=BASE, session=FakeSession(handler))
    assert result.status == ProbeStatus.VERIFIED
    assert result.observed["gcd"] is False
    assert result.observed["gcd_off"].startswith("HTTP 500")


def test_load_failure_is_classified():
    def handler(url, payload):
        return FakeResponse(500, {"src": "llama-swap", "error":
            {"message": "unspecific error: upstream command exited prematurely"}})

    result = probe_model("broken-model", base_url=BASE, session=FakeSession(handler))
    assert result.status == ProbeStatus.LOAD_FAILED
    assert "HTTP 500" in result.error and "exited prematurely" in result.error
    assert result.observed == {}  # nothing was observed: the model never answered


def test_unknown_endpoint_is_not_chat():
    def handler(url, payload):
        return FakeResponse(404, {"error": {"message": "unknown endpoint: /v1/chat/completions"}})

    result = probe_model("qwen3-forced-aligner", base_url=BASE, session=FakeSession(handler))
    assert result.status == ProbeStatus.NOT_CHAT


def test_network_error_is_unreachable():
    def handler(url, payload):
        raise ConnectionError("connection refused")

    result = probe_model("down", base_url=BASE, session=FakeSession(handler))
    assert result.status == ProbeStatus.UNREACHABLE
    assert result.error == "ConnectionError"


def test_embedding_probe_reports_dimensions():
    result = probe_model("small-embed", base_url=BASE, embedding=True,
                         session=FakeSession(qwen_like_handler))
    assert result.status == ProbeStatus.VERIFIED
    assert result.embedding is True
    assert result.observed == {"embedding_dims": 3}


# --- apply_results -------------------------------------------------------------------------------------


def verified_result(model="fresh-model", **kwargs):
    observed = kwargs.pop("observed", {"system": True, "tools": True, "thinking": "toggle",
                                       "gcd": True, "text_format": True})
    return ProbeResult(model=model, status=ProbeStatus.VERIFIED, probed_at=FIXED_NOW.isoformat(),
                       served_by="served/model", context_size=kwargs.pop("context_size", 131072),
                       observed=observed, **kwargs)


def test_verified_result_promotes_a_new_entry():
    new, excluded = apply_results(OVERLAY, [verified_result()], catalog=catalog_for())
    assert excluded == []
    entry = next(e for e in new["models"] if e["model"] == "fresh-model")
    assert entry["name"] == "Fresh Model"  # display name from the discovery metadata
    assert entry["group"] == "fresh"
    assert entry["unverified"] is False
    assert entry["supports_thinking"] is True
    assert entry["supports_tools"] is True
    assert entry["supports_gcd"] is True
    assert entry["prompt_formats"] == ["chat", "text"]
    assert entry["context_size"] == 131072  # the limit reported by the endpoint is persisted
    assert entry["probe"]["status"] == "verified"
    assert entry["probe"]["served_by"] == "served/model"
    assert entry["probe"]["at"] == FIXED_NOW.isoformat()
    # Everything else is untouched: comments, curated entries (notes included), key order.
    assert new["$comment"] == ["keep me"]
    curated = next(e for e in new["models"] if e["model"] == "qwen3.5-9b")
    assert curated == OVERLAY["models"][0]
    assert new["models"][-1] is entry  # appended


def test_verified_result_updates_an_existing_entry_without_touching_curation():
    new, _ = apply_results(OVERLAY, [verified_result(model="qwen3.5-9b", context_size=262144,
                                                     observed={"thinking": "none"})],
                           catalog=catalog_for())
    entry = next(e for e in new["models"] if e["model"] == "qwen3.5-9b")
    assert entry["supports_thinking"] is False  # observed
    assert entry["notes"] == "human note"  # curated fields are never rewritten
    assert entry["name"] == "Qwen3.5 9B"
    assert entry["supports_tools"] is True  # inconclusive probes leave the flags as they are
    assert entry["prompt_formats"] == ["chat", "text"]
    assert entry["unverified"] is False


def test_failure_records_the_attempt_without_touching_flags():
    failed = ProbeResult(model="broken-model", status=ProbeStatus.LOAD_FAILED,
                         probed_at=FIXED_NOW.isoformat(), error="HTTP 500: upstream command exited")
    new, _ = apply_results(OVERLAY, [failed], catalog=catalog_for())
    entry = next(e for e in new["models"] if e["model"] == "broken-model")
    assert entry["unverified"] is True
    assert entry["supports_thinking"] is False  # conservative, like an unknown discovered model
    assert entry["supports_tools"] is False
    assert entry["prompt_formats"] == ["chat"]  # not the less conservative exact-entry default
    assert entry["probe"]["status"] == "load_failed"
    assert "exited" in entry["probe"]["error"]

    unreachable = ProbeResult(model="stale-entry", status=ProbeStatus.UNREACHABLE,
                              probed_at=FIXED_NOW.isoformat(), error="Timeout")
    new, _ = apply_results(OVERLAY, [unreachable], catalog=catalog_for())
    entry = next(e for e in new["models"] if e["model"] == "stale-entry")
    assert entry["supports_thinking"] is True  # the curated flag survives
    assert entry["probe"]["status"] == "unreachable"


def test_not_chat_excludes_the_id_and_removes_an_entry():
    result = ProbeResult(model="stale-entry", status=ProbeStatus.NOT_CHAT,
                         probed_at=FIXED_NOW.isoformat(), error="HTTP 404: unknown endpoint")
    new, excluded = apply_results(OVERLAY, [result], catalog=catalog_for())
    assert excluded == ["stale-entry"]
    assert "stale-entry" in new["discovery"]["exclude_patterns"]
    assert all(e["model"] != "stale-entry" for e in new["models"])
    # Idempotent: a second run does not duplicate the pattern.
    new2, excluded2 = apply_results(new, [result], catalog=catalog_for())
    assert excluded2 == []
    assert new2["discovery"]["exclude_patterns"].count("stale-entry") == 1


# --- write_overlay --------------------------------------------------------------------------------------


def test_write_overlay_is_atomic_and_parsable(tmp_path: Path):
    path = tmp_path / "models.json"
    raw = {"version": 2, "models": [{"model": "x", "group": "g", "name": "X"}]}
    write_overlay(path, raw)
    assert json.loads(path.read_text(encoding="utf-8")) == raw
    text = path.read_text(encoding="utf-8")
    assert text.startswith('{\n  "version": 2') and text.endswith("}\n")
    assert len(list(tmp_path.iterdir())) == 1  # the temp file is gone after the rename


def test_write_overlay_follows_a_symlink(tmp_path: Path):
    # The repo ships resources/models.json as a symlink to the packaged file: the write must update
    # the target and keep the link (a rename over the link would replace it with a regular file).
    target = tmp_path / "packaged.json"
    target.write_text(json.dumps({"version": 2, "models": []}), encoding="utf-8")
    link = tmp_path / "resources.json"
    link.symlink_to(target)
    write_overlay(link, {"version": 2, "models": [{"model": "x", "group": "g", "name": "X"}]})
    assert link.is_symlink()
    assert json.loads(target.read_text(encoding="utf-8"))["models"][0]["model"] == "x"
    assert len(list(tmp_path.iterdir())) == 2  # no leftover temp file


def test_write_overlay_keeps_the_prettier_style(tmp_path: Path):
    # The committed overlay is prettier-formatted; probe writes must keep that style so the diff
    # stays minimal: short scalar arrays inline, long ones one-per-line, empty containers compact.
    long_pattern = "*" + "x" * 90 + "*"
    raw = {
        "version": 2,
        "discovery": {"exclude_patterns": ["*asr*", long_pattern]},
        "models": [{"model": "m", "group": "g", "name": "M", "prompt_formats": ["chat", "text"],
                    "tags": [], "meta": {}}],
    }
    path = tmp_path / "models.json"
    write_overlay(path, raw)
    text = path.read_text(encoding="utf-8")
    assert '"prompt_formats": ["chat", "text"]' in text
    assert '"tags": []' in text and '"meta": {}' in text
    assert '"exclude_patterns": [\n' in text  # too long to inline: wrapped
    assert json.loads(text) == raw
    # Idempotent: reformatting what the writer produced changes nothing.
    again = tmp_path / "again.json"
    write_overlay(again, json.loads(text))
    assert again.read_text(encoding="utf-8") == text


# --- selection ------------------------------------------------------------------------------------------


def test_probe_mode_parsing():
    assert probe_mode({}) is None
    for value in ("0", "false", "off", "no", " ", "maybe"):
        assert probe_mode({capability_probe.MODEL_PROBE_ENV: value}) is None
    for value in ("1", "true", "on", "yes", " ON "):
        assert probe_mode({capability_probe.MODEL_PROBE_ENV: value}) == capability_probe.PROBE_MODE_ON
    for value in ("all", "force", "ALL"):
        assert probe_mode({capability_probe.MODEL_PROBE_ENV: value}) == capability_probe.PROBE_MODE_ALL


def test_select_targets_skips_verified_and_recent_failures():
    overlay = json.loads(json.dumps(OVERLAY))
    overlay["models"].append({
        "model": "retry-model", "group": "x", "name": "Retry", "unverified": True,
        "probe": {"status": "load_failed", "at": (FIXED_NOW - timedelta(hours=1)).isoformat()},
    })
    overlay["models"].append({
        "model": "old-failure", "group": "x", "name": "Old", "unverified": True,
        "probe": {"status": "load_failed", "at": (FIXED_NOW - timedelta(hours=25)).isoformat()},
    })
    discovered = DISCOVERED + [{"id": "retry-model"}, {"id": "old-failure"}]
    catalog = catalog_for(overlay, discovered)

    targets, skipped = select_targets(catalog, overlay, mode="on", now=FIXED_NOW)
    assert {m.model for m in targets} == {"fresh-model", "broken-model", "aligner-tool",
                                          "small-embed", "old-failure"}
    reasons = dict(skipped)
    assert reasons["qwen3.5-9b"] == "already verified"
    assert "retrying later" in reasons["retry-model"]

    # mode=all re-probes the verified model but still respects the cooldown ...
    targets, skipped = select_targets(catalog, overlay, mode="all", now=FIXED_NOW)
    assert "qwen3.5-9b" in {m.model for m in targets}
    assert "retry-model" not in {m.model for m in targets}
    # ... while an explicit model list forces everything.
    targets, _ = select_targets(catalog, overlay, mode="on", only=["retry-model", "qwen3.5-9b"],
                                now=FIXED_NOW)
    assert {m.model for m in targets} == {"retry-model", "qwen3.5-9b"}


def test_select_targets_skips_api_hosts_and_orders_loaded_first():
    overlay = json.loads(json.dumps(OVERLAY))
    overlay["models"].append({"model": "gpt-5.6-luna", "model_host": "openai", "group": "openai",
                              "name": "GPT 5.6 Luna", "supports_system_prompt": True,
                              "prompt_formats": ["chat"]})
    catalog = capabilities.build_catalog(capabilities.parse_overlay(overlay), DISCOVERED,
                                         environ={"OPENAI_API_KEY": "sk-x"})
    _, skipped = select_targets(catalog, overlay, mode="on", only=["gpt-5.6-luna"])
    assert skipped == [("gpt-5.6-luna", "API model hosts are not probed")]

    metas = {"broken-model": {"status": {"value": "loaded"}}}
    targets, _ = select_targets(catalog_for(), overlay, mode="on", metas=metas)
    assert targets[0].model == "broken-model"  # probing a loaded model evicts nothing


# --- probe_and_update ------------------------------------------------------------------------------------


def write_tmp_overlay(tmp_path: Path) -> Path:
    path = tmp_path / "models.json"
    path.write_text(json.dumps(OVERLAY), encoding="utf-8")
    return path


def test_probe_and_update_writes_verified_results(tmp_path: Path):
    path = write_tmp_overlay(tmp_path)
    report = probe_and_update(environ=ENDPOINT, path=path, only=["fresh-model"],
                              session=FakeSession(qwen_like_handler),
                              fetcher=lambda base, key: DISCOVERED, now=FIXED_NOW)
    assert report.error is None and report.written is True
    assert [r.model for r in report.results] == ["fresh-model"]
    raw = json.loads(path.read_text(encoding="utf-8"))
    entry = next(e for e in raw["models"] if e["model"] == "fresh-model")
    assert entry["unverified"] is False and entry["probe"]["status"] == "verified"
    assert entry["context_size"] == 131072


def test_probe_and_update_dry_run_does_not_write(tmp_path: Path):
    path = write_tmp_overlay(tmp_path)
    before = path.read_bytes()
    report = probe_and_update(environ=ENDPOINT, path=path, only=["fresh-model"],
                              session=FakeSession(qwen_like_handler),
                              fetcher=lambda base, key: DISCOVERED, dry_run=True)
    assert report.written is False and report.results
    assert path.read_bytes() == before


def test_probe_and_update_reports_a_missing_endpoint(tmp_path: Path):
    path = write_tmp_overlay(tmp_path)
    report = probe_and_update(environ={}, path=path)
    assert report.error and "LLAMA_CPP_BASE_URL" in report.error
    assert report.results == []


def test_probe_and_update_reports_discovery_failure(tmp_path: Path):
    path = write_tmp_overlay(tmp_path)

    def failing_fetcher(base, key):
        raise RuntimeError("model discovery failed: ConnectionError")

    report = probe_and_update(environ=ENDPOINT, path=path, fetcher=failing_fetcher)
    assert report.error and "discovery failed" in report.error
    assert path.read_text(encoding="utf-8") == json.dumps(OVERLAY)  # untouched


def test_probe_and_update_excludes_not_chat_ids(tmp_path: Path):
    path = write_tmp_overlay(tmp_path)

    def handler(url, payload):
        return FakeResponse(404, {"error": {"message": "unknown endpoint: /v1/chat/completions"}})

    report = probe_and_update(environ=ENDPOINT, path=path, only=["aligner-tool"],
                              session=FakeSession(handler),
                              fetcher=lambda base, key: DISCOVERED)
    assert report.excluded == ["aligner-tool"]
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert "aligner-tool" in raw["discovery"]["exclude_patterns"]


# --- the startup hook -------------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_probe_thread():
    yield
    capability_probe._probe_thread = None


def test_background_probe_is_off_by_default():
    assert start_background_probe(environ={}) is None


def test_background_probe_runs_when_enabled(monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    def fake_probe_and_update(**kwargs):
        calls.append(kwargs.get("mode") or "")
        return capability_probe.ProbeReport()

    monkeypatch.setattr(capability_probe, "probe_and_update", fake_probe_and_update)
    thread = start_background_probe(environ={capability_probe.MODEL_PROBE_ENV: "on"})
    assert thread is not None and thread.name == "model-capability-probe"
    thread.join(5)
    assert calls == ["on"]
    # A second call while the first finished does not stack threads; a running one is not duplicated.
    assert start_background_probe(environ={capability_probe.MODEL_PROBE_ENV: "on"}) is not None
