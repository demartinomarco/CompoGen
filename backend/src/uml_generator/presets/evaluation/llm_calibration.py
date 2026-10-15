"""Module for LLM calibration of UML diagram evaluations.

Provides structures and utilities to generate calibration pairs (correct/incorrect)
and evaluate them using an LLM judge to establish a baseline for performance.
"""

# src/uml_generator/presets/evaluation/llm_calibration.py

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.models import Experiment, ModelHost
from uml_generator.evalutation.types import PreparedEvaluation
from uml_generator.presets.evaluation.llm_evaluator import (
    EvaluatorSpec,
    build_llm_evaluator,
    discover_evaluator_specs,
    make_evaluator_name,
)
from uml_generator.presets.evaluation.llm_evaluator_units import LLMEvaluationUnit
from uml_generator.runners.evaluation_runner import run_evaluation
from uml_generator.storage.dataset_store import (
    DatasetItem,
    DiagramReference,
    get_dataset_item,
    get_dataset_store,
)

PairKind = Literal["correct", "incorrect"]
EvalMode = Literal["intrinsic", "extrinsic"]


@dataclass(frozen=True)
class DiagramRole:
    """
    Stable, aggregation-friendly diagram selector.

    Examples:
    - DiagramRole(tag="base", version=0)    -> base_0
    - DiagramRole(tag="base", version=1)    -> base_1
    - DiagramRole(tag="shuffle", version=0) -> base_0_shuffle
    - DiagramRole(tag="shuffle", version=1) -> base_1_shuffle
    """

    tag: str
    version: int

    @property
    def id(self) -> str:
        """Returns the unique identifier for the diagram role."""
        if self.tag == "base":
            return f"base_{self.version}"
        if self.tag == "shuffle":
            return f"base_{self.version}_shuffle"
        return f"{self.tag}_{self.version}"


@dataclass(frozen=True)
class CalibrationPairSpec:
    """
    Describes one dataset-specific calibration pair template.

    reference_role is used only for extrinsic evaluation.
    candidate_from_other_item=True means the candidate diagram is selected from
    the compared item B while the specification/reference item remains A.
    """

    pair_kind: PairKind
    reference_role: DiagramRole | None
    candidate_role: DiagramRole
    candidate_from_other_item: bool = False

    @property
    def id(self) -> str:
        """Returns the unique identifier for the pair specification."""
        ref = self.reference_role.id if self.reference_role else "none"
        candidate_scope = "other" if self.candidate_from_other_item else "same"
        return (
            f"{self.pair_kind}"
            f"__ref-{ref}"
            f"__cand-{candidate_scope}-{self.candidate_role.id}"
        )


@dataclass(frozen=True)
class CalibrationCase:
    """
    Fully materialized calibration case.

    All important metadata is encoded into:
    - group_id()
    - run_id()
    - reference_id

    This makes the downstream CSV aggregator easy: it can split on "__" and
    "key=value" without needing to parse prompts or inspect diagrams.
    """

    dataset_name: str
    expected_decision: bool
    pair_kind: PairKind
    eval_mode: EvalMode
    reference_item_id: str
    candidate_item_id: str
    reference_role: DiagramRole | None
    candidate_role: DiagramRole
    pair_template_id: str

    @property
    def id(self) -> str:
        """Returns a detailed unique identifier for the calibration case, encoding all metadata."""
        ref_role = self.reference_role.id if self.reference_role else "none"
        return "__".join(
            [
                "llm-calibration",
                f"dataset={self.dataset_name}",
                f"mode={self.eval_mode}",
                f"kind={self.pair_kind}",
                f"expected={str(self.expected_decision).lower()}",
                f"ref_item={_safe_id(self.reference_item_id)}",
                f"cand_item={_safe_id(self.candidate_item_id)}",
                f"ref_role={ref_role}",
                f"cand_role={self.candidate_role.id}",
                f"template={self.pair_template_id}",
            ]
        )


@dataclass(frozen=True)
class LLMCalibrationEvaluationUnit(LLMEvaluationUnit):
    """
    Subclass of LLMEvaluationUnit so the existing LLMEvaluator can consume it.

    The evaluator only needs:
    - experiment.generated_diagram
    - specification
    - eval_type
    - reference_id
    - reference_diagram

    The overridden group_id/run_id make evaluation.json rows easy to aggregate.
    """

    calibration_case: CalibrationCase = field(kw_only=True)

    def group_id(self) -> str:
        """Returns the group identifier for aggregation, based on dataset, mode, kind, and expectation."""
        return "__".join(
            [
                "llm-calibration",
                f"dataset={self.calibration_case.dataset_name}",
                f"mode={self.calibration_case.eval_mode}",
                f"kind={self.calibration_case.pair_kind}",
                f"expected={str(self.calibration_case.expected_decision).lower()}",
            ]
        )

    def run_id(self) -> str:
        """Returns the run identifier, which is the calibration case ID."""
        return self.calibration_case.id


SE2_EXAMS_CORRECT_EXTRINSIC_SPECS: tuple[CalibrationPairSpec, ...] = (
    # base 0 as reference and base 1 as candidate
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="base", version=1),
    ),
    # base 1 as reference and base 0 as candidate
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="base", version=1),
        candidate_role=DiagramRole(tag="base", version=0),
    ),
    # base 0 as reference and shuffle 0 as candidate
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="shuffle", version=0),
    ),
    # base 1 as reference and shuffle 1 as candidate
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="base", version=1),
        candidate_role=DiagramRole(tag="shuffle", version=1),
    ),
    # base 0 as reference and rename 0 as candidate
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="rename", version=0),
    ),
    # base 1 as reference and rename 1 as candidate
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="base", version=1),
        candidate_role=DiagramRole(tag="rename", version=1),
    ),
    # base 0 as reference and shuffle_rename 0 as candidate
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="shuffle_rename", version=0),
    ),
    # base 1 as reference and shuffle_rename 1 as candidate
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="base", version=1),
        candidate_role=DiagramRole(tag="shuffle_rename", version=1),
    ),
)

SE2_EXAMS_INCORRECT_EXTRINSIC_SPECS: tuple[CalibrationPairSpec, ...] = (
    # base 0 as reference and base 0 of the other item as candidate (same role, different spec)
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="base", version=0),
        candidate_from_other_item=True,
    ),
    # base 1 as reference and base 1 of the other item as candidate (same role, different spec)
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=1),
        candidate_role=DiagramRole(tag="base", version=1),
        candidate_from_other_item=True,
    ),
    # base 0 as reference and base 1 of the other item as candidate
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="base", version=1),
        candidate_from_other_item=True,
    ),
    # base 1 as reference and base 0 of the other item as candidate
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=1),
        candidate_role=DiagramRole(tag="base", version=0),
        candidate_from_other_item=True,
    ),
    # base 0 as reference and rename 0 of the other item as candidate
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="rename", version=0),
        candidate_from_other_item=True,
    ),
    # base 1 as reference and rename 1 of the other item as candidate
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=1),
        candidate_role=DiagramRole(tag="rename", version=1),
        candidate_from_other_item=True,
    ),
    # base 0 as reference and shuffle 0 of the other item as candidate
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="shuffle", version=0),
        candidate_from_other_item=True,
    ),
    # base 1 as reference and shuffle 1 of the other item as candidate
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=1),
        candidate_role=DiagramRole(tag="shuffle", version=1),
        candidate_from_other_item=True,
    ),
)

LISSA_CORRECT_EXTRINSIC_SPECS: tuple[CalibrationPairSpec, ...] = (
    # base 0 as reference and details 0 as candidate (only teammates has details)
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="details", version=0),
    ),
    # details 0 as reference and base 0 as candidate
    CalibrationPairSpec(
        pair_kind="correct",
        reference_role=DiagramRole(tag="details", version=0),
        candidate_role=DiagramRole(tag="base", version=0),
    ),
)

LISSA_INCORRECT_EXTRINSIC_SPECS: tuple[CalibrationPairSpec, ...] = (
    # base 0 as reference and base 0 of the other item as candidate
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="base", version=0),
        candidate_from_other_item=True,
    ),
    # base 0 as reference and details 0 of the other item (teammates) as candidate
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="base", version=0),
        candidate_role=DiagramRole(tag="details", version=0),
        candidate_from_other_item=True,
    ),
    # details 0 as reference (teammates only) and base 0 of the other item as candidate
    CalibrationPairSpec(
        pair_kind="incorrect",
        reference_role=DiagramRole(tag="details", version=0),
        candidate_role=DiagramRole(tag="base", version=0),
        candidate_from_other_item=True,
    ),
)


class LLMCalibrationPreparator:
    """Preparator for LLM calibration evaluation.

    Attributes:
        evaluator_spec: Specification for the LLM evaluator.
    """

    def __init__(self, evaluator_spec: EvaluatorSpec):
        """Initializes the preparator.

        Args:
            evaluator_spec: The specification of the evaluator to use.
        """
        self.evaluator_spec = evaluator_spec

    def prepare(self, experiments: list[Experiment]) -> list[PreparedEvaluation]:
        """Prepares the evaluation units for LLM calibration.

        Args:
            experiments: A list of experiments to use for identifying identity experiments.

        Returns:
            A list of prepared evaluations.
        """
        identity_experiments = [
            experiment
            for experiment in experiments
            if experiment.model_config.model_host == ModelHost.IDENTITY
        ]

        experiments_by_item_and_role = _index_identity_experiments(identity_experiments)
        items_by_dataset = _items_by_dataset()

        prepared: list[PreparedEvaluation] = []

        for dataset_name, items in items_by_dataset.items():
            dataset_key = dataset_name.lower()

            if dataset_key == "se2_exams":
                pair_specs = (
                    SE2_EXAMS_CORRECT_EXTRINSIC_SPECS + SE2_EXAMS_INCORRECT_EXTRINSIC_SPECS
                )
            elif dataset_key == "lissa":
                pair_specs = (
                    LISSA_CORRECT_EXTRINSIC_SPECS + LISSA_INCORRECT_EXTRINSIC_SPECS
                )
            else:
                continue

            for eval_mode in ("extrinsic", "intrinsic"):
                prepared.extend(
                    self._prepare_dataset_cases(
                        dataset_name=dataset_name,
                        items=items,
                        pair_specs=pair_specs,
                        eval_mode=eval_mode,
                        experiments_by_item_and_role=experiments_by_item_and_role,
                    )
                )

        return prepared

    def _prepare_dataset_cases(
        self,
        *,
        dataset_name: str,
        items: list[DatasetItem],
        pair_specs: tuple[CalibrationPairSpec, ...],
        eval_mode: EvalMode,
        experiments_by_item_and_role: dict[tuple[str, str], Experiment],
    ) -> list[PreparedEvaluation]:
        """Prepares calibration cases for a specific dataset.

        Args:
            dataset_name: Name of the dataset.
            items: List of dataset items.
            pair_specs: Specifications for the pairs to generate.
            eval_mode: Evaluation mode ('intrinsic' or 'extrinsic').
            experiments_by_item_and_role: Index of identity experiments.

        Returns:
            A list of prepared evaluations.
        """
        prepared: list[PreparedEvaluation] = []

        for reference_item in items:
            for pair_spec in pair_specs:
                if pair_spec.candidate_from_other_item:
                    candidate_items = [
                        item
                        for item in items
                        if _item_id(item) != _item_id(reference_item)
                    ]
                else:
                    candidate_items = [reference_item]

                for candidate_item in candidate_items:
                    unit = self._make_unit(
                        dataset_name=dataset_name,
                        reference_item=reference_item,
                        candidate_item=candidate_item,
                        pair_spec=pair_spec,
                        eval_mode=eval_mode,
                        experiments_by_item_and_role=experiments_by_item_and_role,
                    )

                    if unit is None:
                        continue

                    prepared.append(
                        PreparedEvaluation(
                            config=EvaluationConfig(
                                model_config=self.evaluator_spec.config
                            ),
                            unit=unit,
                        )
                    )

        return prepared

    def _make_unit(
        self,
        *,
        dataset_name: str,
        reference_item: DatasetItem,
        candidate_item: DatasetItem,
        pair_spec: CalibrationPairSpec,
        eval_mode: EvalMode,
        experiments_by_item_and_role: dict[tuple[str, str], Experiment],
    ) -> LLMCalibrationEvaluationUnit | None:
        """Creates an evaluation unit for a specific pair of items and a pair specification.

        Args:
            dataset_name: Name of the dataset.
            reference_item: The item acting as reference.
            candidate_item: The item acting as candidate.
            pair_spec: The specification for the pair.
            eval_mode: Evaluation mode ('intrinsic' or 'extrinsic').
            experiments_by_item_and_role: Index of identity experiments.

        Returns:
            A calibration evaluation unit, or None if prerequisites (e.g., identity experiment) are missing.
        """
        reference_item_id = _item_id(reference_item)
        candidate_item_id = _item_id(candidate_item)

        candidate_experiment = experiments_by_item_and_role.get(
            (candidate_item_id, pair_spec.candidate_role.id)
        )
        if candidate_experiment is None:
            print(
                "Skipping LLM calibration case because candidate identity "
                f"experiment is missing: item={candidate_item_id}, "
                f"role={pair_spec.candidate_role.id}"
            )
            return None

        reference_diagram: str | None = None
        reference_role: DiagramRole | None = None

        if eval_mode == "extrinsic":
            if pair_spec.reference_role is None:
                raise ValueError(f"Extrinsic case requires reference role: {pair_spec}")

            reference_role = pair_spec.reference_role
            reference_diagram = _diagram_content(reference_item, reference_role)

            if reference_diagram is None:
                print(
                    "Skipping LLM calibration case because reference diagram "
                    f"is missing: item={reference_item_id}, role={reference_role.id}"
                )
                return None

        expected_decision = pair_spec.pair_kind == "correct"

        calibration_case = CalibrationCase(
            dataset_name=dataset_name,
            expected_decision=expected_decision,
            pair_kind=pair_spec.pair_kind,
            eval_mode=eval_mode,
            reference_item_id=reference_item_id,
            candidate_item_id=candidate_item_id,
            reference_role=reference_role,
            candidate_role=pair_spec.candidate_role,
            pair_template_id=pair_spec.id,
        )

        return LLMCalibrationEvaluationUnit(
            experiment=candidate_experiment,
            specification=reference_item.specification_text,
            eval_type=eval_mode,
            reference_id=calibration_case.id,
            reference_diagram=reference_diagram,
            calibration_case=calibration_case,
        )


def run_llm_calibrations(
    model_hosts: Iterable[ModelHost | str] | None = None,
) -> None:
    """
    Runs the calibration only over ModelHost.IDENTITY experiments.

    The LLM judge itself is still selected through EvaluatorSpec, exactly like
    the normal LLM evaluator preset.

    Aggregation notes:
    - evaluator_name identifies the judge model.
    - experiment_group_id starts with "llm-calibration__dataset=...".
    - experiment_run_id contains all pair metadata.
    - result.eval_type is "intrinsic" or "extrinsic".
    - result.reference_id duplicates the full calibration case id.
    - expected label is encoded as "expected=true/false".
    """

    for spec in discover_evaluator_specs(model_hosts=model_hosts):
        run_evaluation(
            filter=_is_identity_experiment,
            preparator=LLMCalibrationPreparator(spec),
            evaluator_name=f"llm_calibration/{make_evaluator_name(spec)}",
            evaluator=build_llm_evaluator(spec),
            skip_completed=False,
            n_jobs=1,
        )


def _is_identity_experiment(experiment: Experiment) -> bool:
    """Checks if an experiment is an identity experiment.

    Args:
        experiment: The experiment to check.

    Returns:
        True if the experiment is an identity experiment, False otherwise.
    """
    return experiment.model_config.model_host == ModelHost.IDENTITY


def _items_by_dataset() -> dict[str, list[DatasetItem]]:
    """Groups dataset items by their dataset name.

    Returns:
        A dictionary mapping dataset names to sorted lists of dataset items.
    """
    grouped: dict[str, list[DatasetItem]] = {}

    for item_id, item in get_dataset_store().items():
        grouped.setdefault(item.dataset_name, []).append(item)

    for dataset_name, items in grouped.items():
        grouped[dataset_name] = sorted(items, key=lambda item: item.item_name)

    return grouped


def _index_identity_experiments(
    experiments: list[Experiment],
) -> dict[tuple[str, str], Experiment]:
    """
    Maps identity experiments to:
        (dataset_item_id, diagram_role_id) -> experiment

    Identity generation stores the selected source diagram index in
    model_config.seed. This mirrors the existing identity generation preset.
    """

    indexed: dict[tuple[str, str], Experiment] = {}

    for experiment in experiments:
        if experiment.model_config.model_host != ModelHost.IDENTITY:
            continue

        item_id = experiment.model_config.dataset_item
        item = get_dataset_item(item_id)
        diagram_index = experiment.model_config.seed

        if diagram_index < 0 or diagram_index >= len(item.diagrams):
            print(
                "Skipping identity experiment with out-of-range diagram seed: "
                f"item={item_id}, seed={diagram_index}"
            )
            continue

        role = _role_for_diagram(item.diagrams[diagram_index])
        indexed[(item_id, role.id)] = experiment

    return indexed


def _role_for_diagram(diagram: DiagramReference) -> DiagramRole:
    """Creates a DiagramRole from a DiagramReference.

    Args:
        diagram: The diagram reference.

    Returns:
        The corresponding DiagramRole.
    """
    tag = diagram.tag or "base"
    return DiagramRole(tag=tag, version=diagram.version)


def _diagram_content(item: DatasetItem, role: DiagramRole) -> str | None:
    """Retrieves the content of a diagram for a given role within a dataset item.

    Args:
        item: The dataset item.
        role: The role of the diagram to retrieve.

    Returns:
        The diagram content if found, otherwise None.
    """
    for diagram in item.diagrams:
        if _role_for_diagram(diagram) == role:
            return diagram.content
    return None


def _item_id(item: DatasetItem) -> str:
    """Generates a unique identifier for a dataset item.

    Args:
        item: The dataset item.

    Returns:
        A string identifier in the format 'dataset_name/item_name'.
    """
    return f"{item.dataset_name}/{item.item_name}"


def _safe_id(value: str) -> str:
    """Escapes special characters in an ID to make it safe for filenames/aggregation.

    Args:
        value: The ID string to escape.

    Returns:
        The escaped ID string.
    """
    return value.replace("/", "~")
