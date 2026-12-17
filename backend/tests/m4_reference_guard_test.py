"""M4 leak prevention: the guard on the user's agent reference diagram (generation service + MCP server) and
an audit of everything the LLM receives during an agentic run."""
from __future__ import annotations

import json
import random
import re

from fastapi.testclient import TestClient

from m1_generation_service_test import ITEM, make_engine, payload
from m3_support import DIAGRAM
from m4_mcp_test import call, memory_provider, services  # noqa: F401 (fixture)
from uml_generator.domains import reference_guard as guard
from uml_generator.domains.contracts.generation import GenerationRequest
from uml_generator.domains.inference import ToolCall
from uml_generator.inference.clients.agentic_tools import AgenticRunState
from uml_generator.inference.clients.base import InferenceClient
from uml_generator.services.generation import app as generation_app
from uml_generator.storage.dataset_store import get_dataset_store


def _item(item_id: str):
    return next(i for i in get_dataset_store().values() if i.make_item_id() == item_id)


def _diagram(item_id: str, tag: str = "base") -> str:
    return next(d.content for d in _item(item_id).diagrams if d.tag == tag)


BASE = _diagram(ITEM)
OTHER_ITEM = "se2_exams_20210624"  # same course, another exam: the closest different item


def _lightly_edited(text: str) -> str:
    lines = text.splitlines()
    body = lines[1:-1]
    body[0] = body[0].replace("]", " X]", 1)  # one component renamed
    body[1] = "' a comment"  # one relation dropped
    return "\n".join([lines[0], *body, "[New Thing] --( Extra_I", lines[-1]])


# --- the guard -------------------------------------------------------------------------------------


def test_thresholds_are_well_above_cross_item_similarity() -> None:
    fps = [(i.make_item_id(), guard.Fingerprint.of(d.content))
           for i in get_dataset_store().values() for d in i.diagrams]
    text = structure = 0.0
    for a_id, a in fps:
        for b_id, b in fps:
            if a_id != b_id:
                t, s = guard.similarity(a, b)
                text, structure = max(text, t), max(structure, s)
    assert text < guard.TEXT_THRESHOLD - 0.2, text  # measured: 0.48
    assert structure < guard.STRUCTURE_THRESHOLD - 0.25, structure  # measured: 0.24 (0.125 without renaming)


def test_copies_of_excluded_diagrams_are_detected() -> None:
    shuffled = BASE.splitlines()
    body = shuffled[1:-1]
    random.Random(0).shuffle(body)
    spaced = re.sub(r" -- ", "   --   ", BASE).replace("@startuml", "@startuml\n' comment\n/' block\n'/")
    for reference in (
        BASE,
        f"```plantuml\n{BASE}\n```",
        "\n".join([shuffled[0], *body, shuffled[-1]]),
        _diagram(ITEM, "rename"),
        _diagram(ITEM, "shuffle_rename"),
        spaced.upper(),
        _lightly_edited(BASE),
    ):
        assert guard.reference_matches_excluded(reference, [ITEM]), reference[:80]
    # the store key form of the id works too; unparsable text falls back to the text check
    store_key = next(k for k, i in get_dataset_store().items() if i.make_item_id() == ITEM)
    assert guard.reference_matches_excluded(BASE, [store_key])
    assert guard.reference_matches_excluded(BASE.replace("--(", "-->>(("), [ITEM])


def _presenter_edits(text: str) -> dict[str, str]:
    """Light edits a presenter might make to the expert diagram (all must still be caught)."""
    lines = text.splitlines()
    comps = sorted(set(re.findall(r"\[([^\]]+)\]", text)))
    aliases = {c: f"C{k}" for k, c in enumerate(comps)}
    aliased = text
    for c, a in aliases.items():
        aliased = aliased.replace(f"[{c}]", a)
    aliased = "\n".join(["@startuml", *(f'component "{c}" as {a}' for c, a in aliases.items()),
                         *aliased.splitlines()[1:]])
    swapped = re.sub(r"^(\[[^\]]+\]) (--\(?) (\w+)$",
                     lambda m: f"{m.group(3)} {')--' if m.group(2) == '--(' else '--'} {m.group(1)}",
                     text, flags=re.MULTILINE)
    renamed = text
    for k, c in enumerate(comps):
        renamed = renamed.replace(f"[{c}]", f"[Part {k}]")
    return {
        "notes and skinparams": "\n".join([lines[0], "skinparam monochrome true", "left to right direction",
                                           f"note right of [{comps[0]}] : a note", *lines[1:]]),
        "component aliases": aliased,
        "swapped sides": swapped,
        "other arrows": text.replace(" --( ", " ..> ").replace(" -- ", " - "),
        "interface naming": re.sub(r"(\w+)_I\b", lambda m: "I" + m.group(1).replace("_", ""), text),
        "every component renamed": renamed,
        "aliases, padded": "\n".join([*aliased.splitlines()[:-1],
                                      *(f"[Extra {k}] --( Extra_{k % 7}_I" for k in range(30)), "@enduml"]),
    }


def test_presenter_edits_of_the_expert_diagram_are_detected() -> None:
    for name, reference in _presenter_edits(BASE).items():
        assert guard.reference_matches_excluded(reference, [ITEM]), name


def test_unrelated_and_other_items_are_accepted() -> None:
    assert not guard.reference_matches_excluded(DIAGRAM, [ITEM])
    assert not guard.reference_matches_excluded(_diagram(OTHER_ITEM), [ITEM])
    assert not guard.reference_matches_excluded(BASE, [])
    assert not guard.reference_matches_excluded(None, [ITEM])


def _agentic_request(reference: str) -> dict:
    return {**payload(), "agentic": {"enabled": True, "reference_diagram": reference}}


def test_generation_service_rejects_a_leaking_reference() -> None:
    engine = make_engine(None)
    generation_app.app.dependency_overrides[generation_app.get_engine] = lambda: engine
    try:
        client = TestClient(generation_app.app)
        rejected = client.post("/v1/generate", json=_agentic_request(_diagram(ITEM, "shuffle")))
        accepted = engine.resolve(
            GenerationRequest.model_validate(_agentic_request(_diagram(OTHER_ITEM))))
    finally:
        generation_app.app.dependency_overrides.clear()
    assert rejected.status_code == 422, rejected.text
    violation = rejected.json()["violations"][0]
    assert violation["rule"] == guard.RULE_ID and violation["field"] == "agentic.reference_diagram"
    assert ITEM not in rejected.text and "exams" not in violation["message"]  # generic message
    assert accepted.options.agentic_reference_diagram == _diagram(OTHER_ITEM)
    # agentic off: the reference is not used, so a stale one left in the form is not a 422
    off = {**payload(), "agentic": {"enabled": False, "reference_diagram": _diagram(ITEM)}}
    assert engine.resolve(GenerationRequest.model_validate(off)).options.agentic_reference_diagram is None


def test_mcp_server_drops_a_leaking_reference(services) -> None:  # noqa: F811
    hidden = {"exclude_item_ids": [ITEM], "reference_diagram": _diagram(ITEM, "rename")}
    result = call("evaluate_diagram", {"diagram": DIAGRAM, "metrics": ["syntax", "codebleu"]}, hidden)
    assert result["ok"] and "reference" not in result
    assert [i["metric"] for i in result["ignored_metrics"]] == ["codebleu"]
    assert "excluded" not in json.dumps(result) and ITEM not in json.dumps(result)
    listed = call("list_metrics", {}, hidden)
    assert "(not available for this generation)" in listed["note"]


# --- audit: what the LLM receives -------------------------------------------------------------------


class RecordingClient(InferenceClient):
    """A fake LLM that probes every tool (with the target's own diagram as the query) and records all the
    text it receives: messages, tool specs and tool results."""

    def __init__(self, probe: str) -> None:
        self.probe = probe
        self.received: list[str] = []

    def generate_with_tools(self, config, request, *, tools, tool_executor, max_tool_iterations):
        self.received += [m.content for m in request.messages]
        self.received += [json.dumps({"name": t.name, "description": t.description, "schema": t.input_schema})
                          for t in tools]
        state = AgenticRunState()
        calls = [
            ToolCall("c1", "search_specifications", {"query": "exam session students grades", "k": 10}),
            ToolCall("c2", "search_specifications", {"query": "exam session students grades",
                                                     "mode": "semantic", "k": 10}),
            ToolCall("c3", "search_diagrams", {"query_diagram": self.probe, "k": 10}),
            ToolCall("c4", "search_diagrams", {"query_diagram": self.probe, "mode": "structural", "k": 10}),
            ToolCall("c5", "evaluate_diagram", {"diagram": self.probe}),
            ToolCall("c6", "evaluate_diagram", {"diagram": DIAGRAM, "metrics": ["heuristics", "codebleu",
                                                                                "graph_similarity"]}),
            ToolCall("c7", "list_metrics", {}),
            ToolCall("c8", "evaluate_diagram", {"diagram": DIAGRAM, "reference_item_id": ITEM,
                                                "exclude_item_ids": []}),
        ]
        for c in calls:
            state.record_tool_call(call_id=c.call_id, name=c.name, arguments=c.arguments)
            result = tool_executor(c)
            self.received.append(json.dumps(result.content))
            state.record_tool_result(result)
        return state.finish(final_text=f"```plantuml\n{DIAGRAM}\n```")

    def generate(self, config, request):
        raise AssertionError("agentic runs use generate_with_tools")

    def generation_info(self):
        return None


def _names(diagram: str) -> set[str]:
    names = set(re.findall(r"\[([^\]]+)\]", diagram))
    names |= set(re.findall(r"\b([A-Za-z0-9]+(?:_[A-Za-z0-9]+)*_I)\b", diagram))
    return {n.strip() for n in names if n.strip()}


def test_nothing_from_excluded_items_reaches_the_llm(services) -> None:  # noqa: F811
    probe = _diagram(ITEM, "shuffle_rename")  # the LLM "guesses" a variant; its echo must not come back
    fake = RecordingClient(probe)
    engine = make_engine(fake)
    engine.service.chat_executor.tool_provider = memory_provider()
    record = engine.generate(
        GenerationRequest.model_validate(_agentic_request(_diagram(OTHER_ITEM, "rename"))))
    excluded = set(record.excluded_item_ids)
    assert ITEM in excluded

    spec = record.config.specification.lower()
    allowed_text = spec + "\n" + "\n".join(
        text.lower() for i in get_dataset_store().values() if i.make_item_id() not in excluded
        for text in [i.specification_text, *(d.content for d in i.diagrams)]
    ) + "\n" + DIAGRAM.lower() + "\n" + probe.lower()
    secrets: set[str] = set()
    for item in get_dataset_store().values():
        if item.make_item_id() in excluded:
            for d in item.diagrams:
                secrets |= {n.lower() for n in _names(d.content)}
                secrets |= {line.strip().lower() for line in d.content.splitlines()
                            if line.strip() and not line.startswith("@")}
    # distinctive excluded content: not in the spec the agent has, not in non-excluded items, not in the
    # agent's own tool arguments
    distinctive = {s for s in secrets if s not in allowed_text}
    assert distinctive, "the audit must check something"

    received = "\n".join(fake.received).lower()
    leaked = sorted(s for s in distinctive if s in received)
    assert not leaked, [(s, received[max(0, received.find(s) - 200):received.find(s) + 60]) for s in leaked[:3]]
    for excluded_id in excluded:
        assert excluded_id.lower() not in received
    assert "expert_median" not in received
    assert "compogen/hidden_context" not in received and "exclude_item_ids" not in received
    assert _diagram(OTHER_ITEM, "rename").lower() not in received  # the user's reference is never echoed


# --- the judge's hardcoded few-shots are the expert diagrams of some items ------------------------------


def test_judge_few_shot_ids_come_from_the_file() -> None:
    from uml_generator.evaluation_api.judge_few_shots import judge_few_shot_item_ids
    assert judge_few_shot_item_ids() == {
        "se2_exams_20210624", "se2_exams_20220907", "se2_exams_20240719"}


def test_judge_is_not_requested_for_a_few_shot_target(services, monkeypatch) -> None:  # noqa: F811
    from uml_generator.evaluation_api import engine as eval_engine_module
    requested: list[list[str]] = []
    original = eval_engine_module.EvaluationEngine.evaluate

    def spy(self, request, *args, **kwargs):
        requested.append([str(getattr(m, "value", m)) for m in request.metrics])
        return original(self, request, *args, **kwargs)

    monkeypatch.setattr(eval_engine_module.EvaluationEngine, "evaluate", spy, raising=False)
    metrics = ["syntax", "llm_judge_spec", "llm_judge_reference"]
    blocked = call("evaluate_diagram", {"diagram": DIAGRAM, "metrics": metrics},
                   {"exclude_item_ids": ["se2_exams/20220907"]})
    assert [i["metric"] for i in blocked["ignored_metrics"]] == ["llm_judge_spec", "llm_judge_reference"]
    assert {i["reason"] for i in blocked["ignored_metrics"]} == {"not available for this specification"}
    assert "20220907" not in json.dumps(blocked)
    assert [r["metric"] for r in blocked["results"]] == ["syntax"]
    assert not any("llm_judge" in m for call_ in requested for m in call_)

    other = call("evaluate_diagram", {"diagram": DIAGRAM, "metrics": ["llm_judge_spec"]},
                 {"exclude_item_ids": [ITEM]})
    assert [r["metric"] for r in other["results"]] == ["llm_judge_spec"]
    assert "ignored_metrics" not in other
