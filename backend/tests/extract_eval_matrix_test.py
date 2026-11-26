"""extract_eval must attribute comparison-matrix values to the right run and reference.

Comparison matrices are matrix[reference][generated]; a run's scores are its column.
"""

from __future__ import annotations

import unittest
from datetime import datetime
from pathlib import Path

from uml_generator.domains.evaluation_models import EvaluationConfig, EvaluationResult
from uml_generator.domains.evaluation_payloads import MatrixResult
from uml_generator.domains.models import Experiment, LlamaCPPParams, ModelConfig, ModelHost, PromptFormat, TaskType
from uml_generator.presets.evaluation.evaluation_common import group_id_for_generated_evaluation
from uml_generator.tools.extract_eval.__main__ import add_matrix_result, build_context, metric_prefix

ITEMS = ["lissa/bbb", "lissa/ms", "lissa/teammates"]


def experiment(item: str) -> Experiment:
    config = ModelConfig(task_type=TaskType.GENERATION, prompt_format=PromptFormat.TEXT, model_host=ModelHost.LLAMACPP,
                         model="Qwen3-4B-Q4_K_M", few_shot_k=0, grammar_prompting=False, dataset_item=item, seed=21,
                         llamacpp=LlamaCPPParams(model_path="./models/Qwen3-4B-Q4_K_M.gguf",
                                                 grammar_constrained_generation=False))
    return Experiment(run_id=f"{item}__seed-21", group_id="llamacpp__Qwen3-4B-Q4_K_M__fs-0__gp-0__gcd-0",
                      generated_diagram="", date=datetime(2026, 1, 1), model_config=config)


class TestMatrixExport(unittest.TestCase):
    def setUp(self):
        self.experiments = [experiment(item) for item in ITEMS]
        self.context = build_context(experiments=self.experiments, experiment_root=Path("experiments"))
        self.group = group_id_for_generated_evaluation(self.experiments[0])

    def export(self, evaluator: str, matrix) -> dict[str, dict]:
        add_matrix_result(self.context, evaluation=EvaluationResult(
            evaluator_name=evaluator, evaluated_at=datetime(2026, 1, 2), experiment_group_id=self.group,
            experiment_run_id="*", eval_id="test", eval_config=EvaluationConfig(),
            result=MatrixResult(item_names=ITEMS, matrix=matrix)))
        return {row["reference_name"]: row for row in self.context.rows.values()}

    def test_each_run_gets_its_column(self):
        # value 10 * reference + generated, so every entry names its own position
        matrix = [[10 * ref + gen for gen in range(3)] for ref in range(3)]
        rows = self.export("codebleu_diagram_base_00", matrix)
        prefix = metric_prefix("codebleu_diagram_base_00")
        for gen, item in enumerate(ITEMS):
            for ref, reference in enumerate(ITEMS):
                self.assertEqual(float(rows[item][f"{prefix}/{reference}"]), 10 * ref + gen,
                                 f"run {item} compared with {reference}")

    def test_single_value_per_run_is_unchanged(self):
        rows = self.export("graph_greedy_matched_fraction_diagonal_base_00", [[0.1], [0.2], [0.3]])
        prefix = metric_prefix("graph_greedy_matched_fraction_diagonal_base_00")
        self.assertEqual([float(rows[item][prefix]) for item in ITEMS], [0.1, 0.2, 0.3])


if __name__ == "__main__":
    unittest.main()
