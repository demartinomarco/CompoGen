from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from uml_generator.domains.inference import StopReason
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor


@dataclass(frozen=True)
class SelectedOutput:
    content: str
    best_effort: bool
    source: str


def join_generated_parts(parts: Sequence[str]) -> str:
    return "\n\n".join(part for part in parts if part).strip()


def select_generation_output(
    *,
    final_text: str | None,
    stop_reason: StopReason,
    diagram_candidates: Sequence[str] = (),
    last_valid_diagram: str | None = None,
    generated_parts: Sequence[str] = (),
) -> SelectedOutput:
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
