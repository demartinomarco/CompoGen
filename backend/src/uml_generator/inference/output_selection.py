from __future__ import annotations

"""Module for selecting the final output from model generation processes.

This module provides logic to determine the most appropriate output (typically a PlantUML diagram)
based on stop reasons, available candidates, and previously validated diagrams.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from uml_generator.domains.inference import StopReason
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor


@dataclass(frozen=True)
class SelectedOutput:
    """Container for the selected model output and its metadata.

    Attributes:
        content: The actual text content of the selected output.
        best_effort: Whether the output is a 'best effort' result rather than a complete stop.
        source: A string identifier indicating the logic path that selected this output.
    """
    content: str
    best_effort: bool
    source: str


def join_generated_parts(parts: Sequence[str]) -> str:
    """Joins a sequence of generated text parts into a single string.

    Args:
        parts: A sequence of strings to be joined.

    Returns:
        A single string consisting of the non-empty parts joined by double newlines, stripped.
    """
    return "\n\n".join(part for part in parts if part).strip()


def select_generation_output(
    *,
    final_text: str | None,
    stop_reason: StopReason,
    diagram_candidates: Sequence[str] = (),
    last_valid_diagram: str | None = None,
    generated_parts: Sequence[str] = (),
) -> SelectedOutput:
    """Selects the best available output based on model state and candidates.

    The selection priority is:
    1. Exact stop with content.
    2. The last complete diagram candidate (including one extracted from final_text).
    3. The last known valid diagram.
    4. The latest diagram candidate.
    5. An extracted diagram from the joined generated parts or final text.

    Args:
        final_text: The final text output from the model.
        stop_reason: The reason the model stopped generating.
        diagram_candidates: A sequence of potential diagram candidates.
        last_valid_diagram: The most recent diagram known to be valid.
        generated_parts: A sequence of parts generated during the process.

    Returns:
        A SelectedOutput instance containing the chosen content and metadata.
    """
    model_output = (final_text or "").strip()

    if stop_reason == StopReason.STOP and model_output:
        return SelectedOutput(
            content=model_output,
            best_effort=False,
            source="model_stop",
        )

    candidates = list(diagram_candidates)
    final_text_diagram = PlantUMLExtractor.extract_last(model_output)
    if final_text_diagram:
        candidates.append(final_text_diagram)

    for diagram in reversed(candidates):
        if PlantUMLExtractor.is_complete(diagram):
            return SelectedOutput(
                content=diagram,
                best_effort=True,
                source="best_effort_complete_diagram_candidate",
            )

    if last_valid_diagram:
        return SelectedOutput(
            content=last_valid_diagram,
            best_effort=True,
            source="best_effort_last_valid_diagram",
        )

    if candidates:
        return SelectedOutput(
            content=candidates[-1],
            best_effort=True,
            source="best_effort_latest_diagram_candidate",
        )

    joined_output = join_generated_parts(generated_parts)
    extracted = PlantUMLExtractor.extract(joined_output or model_output)
    return SelectedOutput(
        content=extracted,
        best_effort=True,
        source="best_effort_extracted_output" if extracted else "best_effort_empty_output",
    )


FINAL_ANSWER = "final_answer"
LAST_VALID_EVALUATED_CANDIDATE = "last_valid_evaluated_candidate"
LAST_CANDIDATE = "last_candidate"


def select_mcp_agentic_output(
    *,
    final_text: str | None,
    stop_reason: StopReason,
    diagram_candidates: Sequence[str] = (),
    last_evaluated_valid_diagram: str | None = None,
    generated_parts: Sequence[str] = (),
) -> SelectedOutput:
    """Output of an agentic run with the MCP tools (M4, decided by the orchestrator).

    1. ``final_answer``: the final answer, if it contains a diagram;
    2. ``last_valid_evaluated_candidate``: else the last candidate whose ``evaluate_diagram`` result
       reported valid syntax;
    3. ``last_candidate``: else the last diagram candidate;
    4. else the legacy extraction from the generated text (``best_effort_extracted_output`` /
       ``best_effort_empty_output``).

    ``source`` is the rule that chose the output (shown in the trace and the record).
    """
    model_output = (final_text or "").strip()
    if PlantUMLExtractor.extract_last(model_output):
        return SelectedOutput(content=model_output, best_effort=stop_reason != StopReason.STOP,
                              source=FINAL_ANSWER)
    if last_evaluated_valid_diagram:
        return SelectedOutput(content=last_evaluated_valid_diagram, best_effort=True,
                              source=LAST_VALID_EVALUATED_CANDIDATE)
    if diagram_candidates:
        return SelectedOutput(content=diagram_candidates[-1], best_effort=True, source=LAST_CANDIDATE)
    extracted = PlantUMLExtractor.extract(join_generated_parts(generated_parts) or model_output)
    return SelectedOutput(content=extracted, best_effort=True,
                          source="best_effort_extracted_output" if extracted else "best_effort_empty_output")
