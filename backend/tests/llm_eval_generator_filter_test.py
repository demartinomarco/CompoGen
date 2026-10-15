"""run_llm_evaluations(generator_hosts=...) must restrict which generated diagrams are judged."""

from __future__ import annotations

import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

# stand-ins for the provider SDKs imported by the evaluator module; no API is contacted
for name in ("google", "google.genai", "google.genai.types", "google.genai.errors", "openai", "mistralai"):
    sys.modules.setdefault(name, mock.MagicMock())

from uml_generator.domains.models import (  # noqa: E402
    Experiment, LlamaCPPParams, ModelConfig, ModelHost, PromptFormat, TaskType)
from uml_generator.presets.evaluation import llm_evaluator  # noqa: E402
from uml_generator.storage.experiment_store import write_experiment_result  # noqa: E402

GEMINI_JUDGE = dict(llm_evaluator.REMOTE_EVALUATE_ALL_MODELS)[ModelHost.GEMINI]


def experiment(host: ModelHost, model: str) -> Experiment:
    config = ModelConfig(
        task_type=TaskType.GENERATION, prompt_format=PromptFormat.TEXT, model_host=host, model=model,
        few_shot_k=0, grammar_prompting=False, dataset_item="se2_exams/20200904", seed=21,
        llamacpp=LlamaCPPParams(model_path=f"./models/{model}.gguf") if host == ModelHost.LLAMACPP else None)
    return Experiment(run_id="se2_exams/20200904__seed-21", group_id=f"{host.value}__{model}",
                      generated_diagram="@startuml\n@enduml", date=datetime.now(), model_config=config)


class TestGeneratorHostsFilter(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.experiments = [
            experiment(ModelHost.LLAMACPP, "Qwen3-4B-Q4_K_M"),
            experiment(ModelHost.GEMINI, "gemini-3-flash-preview"),
            experiment(ModelHost.IDENTITY, "identity"),
        ]
        for e in self.experiments:
            write_experiment_result(self.root, e, prompt="")
        patcher = mock.patch.object(llm_evaluator, "root", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_filter_keeps_only_generations_of_the_given_hosts(self):
        judged = llm_evaluator._judged_experiment_filter([ModelHost.LLAMACPP])
        self.assertEqual([e.model_config.model_host for e in self.experiments if judged(e)], [ModelHost.LLAMACPP])

    def test_default_judges_every_diagram_including_the_ground_truth(self):
        judged = llm_evaluator._judged_experiment_filter(None)
        self.assertEqual(sum(judged(e) for e in self.experiments), 3)  # ground truth is judged as a baseline

    def test_remote_judge_on_local_generations_has_no_self_judging_spec(self):
        specs = llm_evaluator.discover_evaluator_specs(
            model_hosts=[ModelHost.GEMINI], generator_hosts=[ModelHost.LLAMACPP])
        self.assertEqual([(s.key, s.self_eval, s.remote_eval_all) for s in specs],
                         [(f"gemini__{GEMINI_JUDGE}", False, True)])

    def test_without_filter_gemini_generations_add_a_self_judging_spec(self):
        # the Gemini generator (gemini-3-flash-preview) differs from the Gemini judge, so it gets
        # its own self-judging spec next to the judge that evaluates everything
        specs = llm_evaluator.discover_evaluator_specs(model_hosts=[ModelHost.GEMINI])
        self.assertEqual(sorted((s.key, s.self_eval, s.remote_eval_all) for s in specs),
                         sorted([("gemini__gemini-3-flash-preview", True, False),
                                 (f"gemini__{GEMINI_JUDGE}", False, True)]))


if __name__ == "__main__":
    unittest.main()
