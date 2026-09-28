"""Thread-parallel evaluation: concurrent, every result stored, resumable after a restart."""

from __future__ import annotations

import shutil
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from uml_generator.domains.evaluation_models import EvaluationConfig
from uml_generator.domains.evaluation_payloads import SyntaxResult
from uml_generator.domains.models import Experiment, ModelConfig, ModelHost, PromptFormat, TaskType
from uml_generator.evalutation.preparators import SingleEvaluationPreparator
from uml_generator.runners import evaluation_planner, evaluation_runner
from uml_generator.storage.evaluation_store import load_all_evaluations
from uml_generator.storage.experiment_store import load_all_experiments, write_experiment_result


class SlowJudge:
    """Fake remote judge: waits like an API call and records how many calls overlap."""

    def __init__(self):
        self.calls = 0
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()

    def __call__(self, config, unit):
        with self._lock:
            self.calls += 1
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        with self._lock:
            self.active -= 1
        return SyntaxResult(is_valid=True, errors=[])


class TestThreadParallelEvaluation(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        experiments_root, self.evaluations_root = self.tmp / "experiments", self.tmp / "evaluations"
        for i in range(6):
            config = ModelConfig(task_type=TaskType.GENERATION, prompt_format=PromptFormat.TEXT,
                                 model_host=ModelHost.LLAMACPP, model="m", few_shot_k=0,
                                 grammar_prompting=False, dataset_item=f"ds/item{i}", seed=21)
            write_experiment_result(experiments_root, Experiment(
                run_id=f"ds/item{i}__seed-21", group_id="llamacpp__m", generated_diagram="",
                date=datetime.now(), model_config=config), prompt="")
        self.experiments = load_all_experiments(experiments_root)
        for target, value in ((evaluation_runner, "eval_root_dir"), ):
            patcher = mock.patch.object(target, value, self.evaluations_root)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(evaluation_runner, "load_all_experiments", lambda _: self.experiments)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.reset_planner()
        self.addCleanup(self.reset_planner)

    @staticmethod
    def reset_planner():  # as in a fresh process
        evaluation_planner._PLAN_CACHE.clear()
        evaluation_planner._COMPLETED_EVALUATION_CACHE = None

    def run_judge(self, judge: SlowJudge) -> None:
        evaluation_runner.run_evaluation(
            filter=lambda e: True,
            preparator=SingleEvaluationPreparator(make_config=lambda _: EvaluationConfig()),
            evaluator_name="fake_judge", evaluator=judge,
            skip_completed=True, n_jobs=3, prefer="threads")

    def test_requests_overlap_and_every_result_is_stored(self):
        judge = SlowJudge()
        self.run_judge(judge)
        self.assertEqual(judge.calls, 6)
        self.assertGreater(judge.max_active, 1)
        self.assertEqual(len(load_all_evaluations(self.evaluations_root)), 6)

    def test_restart_skips_what_is_already_done(self):
        self.run_judge(SlowJudge())
        self.reset_planner()
        judge = SlowJudge()
        self.run_judge(judge)
        self.assertEqual(judge.calls, 0)


if __name__ == "__main__":
    unittest.main()
