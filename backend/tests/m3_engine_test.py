"""M3: single-diagram metric functions and the evaluation engine (mocked embedder / judge / matching)."""
from __future__ import annotations

import threading
import time

import pytest

from m3_support import BROKEN, DIAGRAM, FakeEmbedder, FakeGraphSimilarity, FakeJudge
from uml_generator.domains.contracts.common import CalibrationStatus
from uml_generator.domains.contracts.evaluation import (
    DEFAULT_HEURISTICS,
    EvaluationRequest,
    MetricId,
    MetricStatus,
    find_calibration,
)
from uml_generator.evaluation_api import metrics as m
from uml_generator.evaluation_api.engine import EvaluationEngine, EvaluationInputError, JobStore
from uml_generator.evalutation.plantuml_parser.errors import ParserError

SPEC = "An order service and a payment service; the web frontend places orders."


def engine(judge_model: str = "fake-judge", embedding_model: str = "fake-embed", **kwargs) -> EvaluationEngine:
    embedder, judge, similarity = FakeEmbedder(), FakeJudge(judge_model), FakeGraphSimilarity()
    e = EvaluationEngine(
        embedder_factory=lambda model: embedder,
        judge_factory=lambda model, host: judge,
        graph_similarity_factory=lambda steps: similarity,
        default_models=lambda: ((judge_model, "llamacpp"), embedding_model),
        **kwargs,
    )
    e.fakes = (embedder, judge, similarity)
    return e


# --- metric functions --------------------------------------------------------------------------------


def test_syntax_function() -> None:
    assert m.evaluate_syntax(None, DIAGRAM).decision is True
    bad = m.evaluate_syntax(None, BROKEN)
    assert bad.decision is False and bad.raw_value == 0.0 and bad.details["errors"]


def test_embedding_functions_use_the_matrix_primitive() -> None:
    cfg = m.MetricConfig(embedder=FakeEmbedder())
    same = m.evaluate_embedding_reference(None, DIAGRAM, DIAGRAM, cfg).raw_value
    spec = m.evaluate_embedding_spec(SPEC, DIAGRAM, None, cfg).raw_value
    assert same == pytest.approx(1.0) and 0 < spec < 1
    with pytest.raises(ValueError):
        m.evaluate_embedding_spec(None, DIAGRAM, None, cfg)


def test_judge_functions_and_unparsed_answers() -> None:
    cfg = m.MetricConfig(judge=FakeJudge())
    assert m.evaluate_llm_judge_reference(SPEC, DIAGRAM, DIAGRAM, cfg).decision is True
    unparsed = m.evaluate_llm_judge_spec(SPEC, DIAGRAM, None, m.MetricConfig(judge=FakeJudge(answer="maybe")))
    assert unparsed.decision is False and unparsed.details["unparsed_response"]


def test_graph_similarity_function() -> None:
    cfg = m.MetricConfig(embedder=FakeEmbedder(), graph_similarity=FakeGraphSimilarity())
    assert m.evaluate_graph_similarity(None, DIAGRAM, DIAGRAM, cfg).raw_value == pytest.approx(1.0)
    broken = m.evaluate_graph_similarity(None, BROKEN, DIAGRAM, cfg)
    assert broken.raw_value is None and "does not parse" in broken.details["reason"]


def test_graph_similarity_real_matching_with_few_steps() -> None:
    from uml_generator.evalutation.graph_similarity import GraphSimilarity

    cfg = m.MetricConfig(embedder=FakeEmbedder(), graph_similarity=GraphSimilarity(steps=100))
    score = m.evaluate_graph_similarity(None, DIAGRAM, DIAGRAM, cfg).raw_value
    assert 0.0 <= score <= 1.0


def test_heuristics_function() -> None:
    out = m.evaluate_heuristics(None, DIAGRAM)
    assert list(out.values) == list(DEFAULT_HEURISTICS)
    assert out.values["num_components"] == 3
    with pytest.raises(ParserError):
        m.evaluate_heuristics(None, BROKEN)


def test_codebleu_function() -> None:
    assert m.evaluate_codebleu(None, DIAGRAM, DIAGRAM).raw_value == pytest.approx(1.0)
    assert m.evaluate_codebleu(None, "no diagram", DIAGRAM).raw_value is None


# --- engine ------------------------------------------------------------------------------------------


def test_default_suite_without_reference_skips_extrinsic_metrics() -> None:
    report = engine().evaluate(EvaluationRequest(candidate=DIAGRAM, specification=SPEC))
    ids = [r.metric for r in report.results]
    assert MetricId.EMBEDDING_REFERENCE not in ids and MetricId.CODEBLEU not in ids
    assert set(ids) == {MetricId.SYNTAX, MetricId.EMBEDDING_SPEC, MetricId.LLM_JUDGE_SPEC, MetricId.HEURISTICS}
    assert all(r.status == MetricStatus.OK for r in report.results)


def test_uncalibrated_models_are_provisional_raw_score_only() -> None:
    report = engine().evaluate(EvaluationRequest(candidate=DIAGRAM, specification=SPEC))
    emb = next(r for r in report.results if r.metric == MetricId.EMBEDDING_SPEC)
    assert emb.provisional and emb.calibration_status == CalibrationStatus.PROVISIONAL
    assert emb.raw_value is not None and emb.threshold is None and emb.decision is None and emb.pi is None
    judge = next(r for r in report.results if r.metric == MetricId.LLM_JUDGE_SPEC)
    assert judge.decision is not None and judge.pi is None and judge.provisional


def test_calibrated_embedding_model_gets_threshold_decision_and_pi() -> None:
    report = engine(embedding_model="embeddinggemma-2").evaluate(EvaluationRequest(
        candidate=DIAGRAM, specification=SPEC, metrics=[MetricId.EMBEDDING_SPEC],
    ))
    result = report.results[0]
    _, entry = find_calibration(MetricId.EMBEDDING_SPEC, model="embeddinggemma-2", backend="llamacpp-gguf")
    assert result.calibration_status == CalibrationStatus.CALIBRATED and not result.provisional
    assert result.threshold == entry.threshold and result.calibration_backend.value == "llamacpp-gguf"
    assert result.decision == (result.raw_value >= entry.threshold)
    assert result.pi in (0.0, 1.0) and result.details["tpr"] == entry.tpr
    assert report.calibration_version.startswith("llamacpp-gguf-embedding-embeddinggemma-2@")


def test_st_hf_calibrations_are_not_used_for_the_remote_backend() -> None:
    report = engine(embedding_model="Qwen/Qwen3-Embedding-4B").evaluate(EvaluationRequest(
        candidate=DIAGRAM, specification=SPEC, metrics=[MetricId.EMBEDDING_SPEC],
    ))
    assert report.results[0].provisional and report.results[0].threshold is None


def test_dataset_reference_uses_every_base_diagram_and_keeps_the_best() -> None:
    e = engine()
    request = EvaluationRequest(
        candidate=DIAGRAM, source_item_id="se2_exams_20200904", reference={"item_id": "se2_exams_20200904"},
        metrics=[MetricId.EMBEDDING_REFERENCE, MetricId.GRAPH_SIMILARITY, MetricId.CODEBLEU, MetricId.LLM_JUDGE_REFERENCE],
    )
    report = e.evaluate(request)
    for result in report.results:
        assert result.status == MetricStatus.OK, result.error
        per_ref = result.details["per_reference"]
        assert [p["reference_id"] for p in per_ref] == ["se2_exams_20200904/v0_base", "se2_exams_20200904/v1_base"]
        values = [p["raw_value"] for p in per_ref if p["raw_value"] is not None]
        if values:
            assert result.raw_value == max(values)
    codebleu = next(r for r in report.results if r.metric == MetricId.CODEBLEU)
    assert codebleu.calibration_id == "icsa2027-codebleu" and codebleu.threshold == pytest.approx(0.5172730201282167)


def test_single_reference_diagram_and_text() -> None:
    e = engine()
    one = e.evaluate(EvaluationRequest(candidate=DIAGRAM, reference={"item_id": "se2_exams/20200904", "diagram_id": "v1_base"},
                                       metrics=[MetricId.EMBEDDING_REFERENCE]))
    assert one.results[0].details["reference_id"] == "se2_exams_20200904/v1_base"
    text = e.evaluate(EvaluationRequest(candidate=DIAGRAM, reference={"text": DIAGRAM}, metrics=[MetricId.EMBEDDING_REFERENCE]))
    assert text.results[0].raw_value == pytest.approx(1.0)


@pytest.mark.parametrize("reference", [
    {"item_id": "nope"},
    {"item_id": "se2_exams_20200904", "diagram_id": "v9_base"},
    {"item_id": "se2_exams_20200904", "diagram_id": "v0_rename"},
])
def test_bad_references_are_input_errors(reference: dict) -> None:
    with pytest.raises(EvaluationInputError):
        engine().evaluate(EvaluationRequest(candidate=DIAGRAM, reference=reference))


def test_explicit_extrinsic_metric_without_reference_is_skipped() -> None:
    result = engine().evaluate_metric(MetricId.GRAPH_SIMILARITY, EvaluationRequest(candidate=DIAGRAM))
    assert result.status == MetricStatus.SKIPPED and "reference" in result.error


def test_heuristics_report_direction_and_expert_medians() -> None:
    result = engine().evaluate_metric(MetricId.HEURISTICS, EvaluationRequest(candidate=DIAGRAM, heuristics="all"))
    assert len(result.heuristics) > 60
    by_name = {h.name: h for h in result.heuristics}
    assert by_name["orphan_components"].direction == "lower_better"
    assert by_name["modularity"].direction == "higher_better" and by_name["modularity"].strict is False
    assert by_name["num_components"].direction == "neutral" and by_name["num_components"].expert_median > 0
    assert set(result.details["expert_medians_by_dataset"]) == {"lissa", "se2_exams"}
    listed = engine().evaluate_metric(MetricId.HEURISTICS, EvaluationRequest(candidate=DIAGRAM, heuristics=["density"]))
    assert [h.name for h in listed.heuristics] == ["density"]
    with pytest.raises(EvaluationInputError):
        engine().evaluate_metric(MetricId.HEURISTICS, EvaluationRequest(candidate=DIAGRAM, heuristics=["bogus"]))


def test_unparseable_candidate() -> None:
    report = engine().evaluate(EvaluationRequest(candidate=BROKEN, specification=SPEC))
    by_id = {r.metric: r for r in report.results}
    assert by_id[MetricId.SYNTAX].decision is False
    assert by_id[MetricId.HEURISTICS].status == MetricStatus.ERROR and "does not parse" in by_id[MetricId.HEURISTICS].error
    assert by_id[MetricId.EMBEDDING_SPEC].status == MetricStatus.OK  # scored on the extracted text, as in ICSA


def test_reduced_graph_steps_are_flagged_provisional() -> None:
    result = engine(embedding_model="embeddinggemma-2").evaluate_metric(MetricId.GRAPH_SIMILARITY, EvaluationRequest(
        candidate=DIAGRAM, reference={"text": DIAGRAM}, options={"graph_similarity_steps": 500},
    ))
    assert result.provisional and result.details["steps"] == 500


def test_graph_scores_and_judge_answers_are_cached() -> None:
    e = engine()
    request = EvaluationRequest(candidate=DIAGRAM, specification=SPEC, reference={"text": DIAGRAM},
                                metrics=[MetricId.GRAPH_SIMILARITY, MetricId.LLM_JUDGE_SPEC])
    e.evaluate(request)
    e.evaluate(request)
    _, judge, similarity = e.fakes
    assert similarity.calls == 1 and judge.calls == 1


def test_metric_timeout_reports_an_error_and_jobs_wait() -> None:
    gate = threading.Event()

    class SlowSimilarity(FakeGraphSimilarity):
        def compute_similarity_pair(self, *args):
            gate.wait(5)
            return super().compute_similarity_pair(*args)

    e = engine()
    e._graph_similarity_factory = lambda steps: SlowSimilarity()
    request = EvaluationRequest(candidate=DIAGRAM, reference={"text": DIAGRAM},
                                metrics=[MetricId.SYNTAX, MetricId.GRAPH_SIMILARITY], options={"metric_timeout_seconds": 0.2})
    report = e.evaluate(request)
    by_id = {r.metric: r for r in report.results}
    assert by_id[MetricId.SYNTAX].status == MetricStatus.OK
    assert by_id[MetricId.GRAPH_SIMILARITY].status == MetricStatus.ERROR and by_id[MetricId.GRAPH_SIMILARITY].details["timeout"]

    jobs = JobStore(e)
    job = jobs.submit(request)
    gate.set()
    for _ in range(100):
        if jobs.get(job.id).status.value in ("done", "error"):
            break
        time.sleep(0.05)
    done = jobs.get(job.id)
    assert done.status.value == "done"
    assert {r.metric: r.status for r in done.report.results}[MetricId.GRAPH_SIMILARITY] == MetricStatus.OK


def test_errors_of_one_metric_do_not_fail_the_report() -> None:
    e = engine()
    e._embedder_factory = lambda model: (_ for _ in ()).throw(ValueError("LLAMA_CPP_BASE_URL is not set"))
    report = e.evaluate(EvaluationRequest(candidate=DIAGRAM, specification=SPEC))
    by_id = {r.metric: r for r in report.results}
    assert by_id[MetricId.EMBEDDING_SPEC].status == MetricStatus.ERROR
    assert by_id[MetricId.SYNTAX].status == MetricStatus.OK


def test_metric_errors_do_not_leak_endpoint_urls() -> None:
    e = engine()
    e._embedder_factory = lambda model: (_ for _ in ()).throw(
        ConnectionError("Server error for url 'http://10.0.0.7:8080/v1/embeddings'")
    )
    result = e.evaluate_metric(MetricId.EMBEDDING_SPEC, EvaluationRequest(candidate=DIAGRAM, specification=SPEC))
    assert result.status == MetricStatus.ERROR
    assert "10.0.0.7" not in result.error and "<url>" in result.error


def test_oversized_inputs_are_rejected() -> None:
    from pydantic import ValidationError

    from uml_generator.domains.contracts.evaluation import MAX_DIAGRAM_CHARS

    with pytest.raises(ValidationError):
        EvaluationRequest(candidate="x" * (MAX_DIAGRAM_CHARS + 1))
    with pytest.raises(ValidationError):
        EvaluationRequest(candidate=DIAGRAM, reference={"text": "x" * (MAX_DIAGRAM_CHARS + 1)})


@pytest.mark.parametrize("model, formats, expected", [
    ("Qwen3-8B-Q4_K_M", None, "text"),            # ICSA Qwen3 judges: text prompt
    ("gemma-3-27b-it-q4_0", None, "chat"),        # ICSA instruction-tuned judges: chat prompt
    ("gemma-3-27b-it-q4_0", ["text"], "text"),    # catalog says chat is unsupported
    ("qwen3.5-9b", ["chat", "text"], "text"),     # the recalibrated default judge (text prompt)
])
def test_llamacpp_judge_prompt_format_follows_the_icsa_rule(model: str, formats, expected: str) -> None:
    from uml_generator.domains.models import ModelHost, PromptFormat
    from uml_generator.evaluation_api.judges import make_judge

    class Registry:
        def registered_hosts(self):
            return {ModelHost.LLAMACPP}

    judge = make_judge(model, "llamacpp", registry=Registry(),
                       prompt_formats=[PromptFormat(f) for f in formats] if formats else None)
    assert judge.config.prompt_format == PromptFormat(expected)


def test_job_store_drops_finished_jobs_before_running_ones() -> None:
    from datetime import datetime, timezone

    from uml_generator.domains.contracts.evaluation import EvaluationJob, EvaluationJobStatus

    jobs = JobStore(engine(), max_jobs=3)
    now = datetime.now(timezone.utc)
    jobs._jobs["running"] = EvaluationJob(id="running", status=EvaluationJobStatus.RUNNING, created_at=now)
    jobs._jobs["done"] = EvaluationJob(id="done", status=EvaluationJobStatus.DONE, created_at=now, finished_at=now)
    jobs._jobs["queued"] = EvaluationJob(id="queued", status=EvaluationJobStatus.QUEUED, created_at=now)
    with jobs._lock:
        jobs._expire()
    assert list(jobs._jobs) == ["running", "queued"]
    jobs.shutdown()
