"""Pure single-diagram metric functions: ``evaluate_<metric>(spec, candidate, reference, cfg)``.

One function per metric of PLAN §2.5. Each returns the raw outcome of one (candidate, reference) pair;
calibration (threshold, decision, π) and multi-reference aggregation are applied by the engine
(`evaluation_api.engine`). The computations are the primitives of ``evalutation/single_diagram.py`` and
``LLMEvaluator.judge``, i.e. the same code the ICSA batch presets run.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from uml_generator.domains.contracts.evaluation import DEFAULT_HEURISTICS, MetricId
from uml_generator.evalutation import single_diagram as primitives


@dataclass
class MetricConfig:
    """Dependencies of the metric functions (all optional; a metric fails if it needs a missing one).

    Attributes:
        embedder: `TextEmbedder` for the embedding metrics and the graph-similarity mask.
        judge: An `evaluation_api.judges.Judge`.
        graph_similarity: A `GraphSimilarity` (e.g. `ParallelGraphSimilarity` or reduced steps).
        heuristics: Heuristic keys to report (default: the 11 of the paper).
        parse_graph: Graph parser (the engine passes a cached one).
    """

    embedder: Any = None
    judge: Any = None
    graph_similarity: Any = None
    heuristics: list[str] = field(default_factory=lambda: list(DEFAULT_HEURISTICS))
    parse_graph: Callable[[str], Any] = primitives.parse_graph


@dataclass
class MetricOutcome:
    """Raw result of one metric on one (candidate, reference) pair.

    ``raw_value`` is the continuous score (or 1.0/0.0 for binary metrics); ``decision`` is set by binary
    metrics (syntax, judges), the engine derives it from the threshold for continuous ones.
    """

    raw_value: float | None
    decision: bool | None = None
    details: dict[str, Any] = field(default_factory=dict)
    values: dict[str, float] | None = None


def _require(value: Any, what: str) -> Any:
    if value is None:
        raise ValueError(f"{what} is required for this metric.")
    return value


def evaluate_syntax(spec: str | None, candidate: str, reference: str | None = None, cfg: MetricConfig | None = None) -> MetricOutcome:
    result = primitives.check_syntax(candidate)
    return MetricOutcome(
        raw_value=1.0 if result.is_valid else 0.0, decision=result.is_valid, details={"errors": result.errors},
    )


def evaluate_codebleu(spec: str | None, candidate: str, reference: str | None, cfg: MetricConfig | None = None) -> MetricOutcome:
    score = primitives.codebleu_score(candidate, _require(reference, "A reference diagram"))
    return MetricOutcome(raw_value=score, details={} if score is not None else {"reason": "diagram not transpilable"})


def evaluate_embedding_spec(spec: str | None, candidate: str, reference: str | None, cfg: MetricConfig) -> MetricOutcome:
    score = primitives.embedding_similarity(_require(cfg.embedder, "An embedder"), _require(spec, "The specification"), candidate)
    return MetricOutcome(raw_value=score)


def evaluate_embedding_reference(spec: str | None, candidate: str, reference: str | None, cfg: MetricConfig) -> MetricOutcome:
    score = primitives.embedding_similarity(_require(cfg.embedder, "An embedder"), _require(reference, "A reference diagram"), candidate)
    return MetricOutcome(raw_value=score)


def _judge(spec: str | None, candidate: str, reference: str | None, cfg: MetricConfig, eval_type: str) -> MetricOutcome:
    judge = _require(cfg.judge, "A judge model")
    result = judge.judge(_require(spec, "The specification"), candidate, eval_type, reference)
    details: dict[str, Any] = {"raw_response": result.raw_response}
    if result.decision is None:
        # ICSA analysis: a judge answer that cannot be parsed counts as a rejection
        details["unparsed_response"] = True
    decision = bool(result.decision)
    return MetricOutcome(raw_value=1.0 if decision else 0.0, decision=decision, details=details)


def evaluate_llm_judge_spec(spec: str | None, candidate: str, reference: str | None, cfg: MetricConfig) -> MetricOutcome:
    return _judge(spec, candidate, None, cfg, "intrinsic")


def evaluate_llm_judge_reference(spec: str | None, candidate: str, reference: str | None, cfg: MetricConfig) -> MetricOutcome:
    return _judge(spec, candidate, _require(reference, "A reference diagram"), cfg, "extrinsic")


def evaluate_graph_similarity(spec: str | None, candidate: str, reference: str | None, cfg: MetricConfig) -> MetricOutcome:
    reference = _require(reference, "A reference diagram")
    candidate_graph = cfg.parse_graph(candidate)
    reference_graph = cfg.parse_graph(reference)
    details: dict[str, Any] = {}
    if candidate_graph is None or reference_graph is None:
        details["reason"] = "candidate does not parse" if candidate_graph is None else "reference does not parse"
        return MetricOutcome(raw_value=None, details=details)
    score = primitives.graph_similarity_score(
        candidate, reference, _require(cfg.embedder, "An embedder"),
        similarity=cfg.graph_similarity, candidate_graph=candidate_graph, reference_graph=reference_graph,
    )
    return MetricOutcome(raw_value=score, details=details)


def evaluate_heuristics(spec: str | None, candidate: str, reference: str | None = None, cfg: MetricConfig | None = None) -> MetricOutcome:
    """All heuristics are computed; ``cfg.heuristics`` selects the reported ones. Raises `ParserError`."""
    values = primitives.heuristics_of(candidate)
    selection = (cfg or MetricConfig()).heuristics
    unknown = [k for k in selection if k not in values]
    if unknown:
        raise ValueError(f"Unknown heuristics: {', '.join(unknown)}")
    return MetricOutcome(raw_value=None, values={k: values[k] for k in selection})


METRIC_FUNCTIONS: dict[MetricId, Callable[..., MetricOutcome]] = {
    MetricId.SYNTAX: evaluate_syntax,
    MetricId.CODEBLEU: evaluate_codebleu,
    MetricId.EMBEDDING_SPEC: evaluate_embedding_spec,
    MetricId.LLM_JUDGE_SPEC: evaluate_llm_judge_spec,
    MetricId.EMBEDDING_REFERENCE: evaluate_embedding_reference,
    MetricId.LLM_JUDGE_REFERENCE: evaluate_llm_judge_reference,
    MetricId.GRAPH_SIMILARITY: evaluate_graph_similarity,
    MetricId.HEURISTICS: evaluate_heuristics,
}
