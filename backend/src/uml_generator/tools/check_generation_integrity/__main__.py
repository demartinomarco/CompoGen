"""Sanity checks on llama.cpp generations, run after generating and before evaluating.

Catches the failure mode of the April 2026 runs, where the client loaded one model and reused it
for every config: all "models" then produce the same text, and chat-format requests to
non-thinking models return reasoning traces. Uses the same runs the evaluation uses (the most
recent complete run per group and run id).
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from uml_generator.domains.models import Experiment, ModelHost
from uml_generator.storage.experiment_store import load_all_experiments

DEFAULT_EXPERIMENT_ROOT = Path("experiments")
DEFAULT_IDENTICAL_THRESHOLD = 0.5


@dataclass
class IntegrityReport:
    runs: int = 0
    missing_model_info: Counter = field(default_factory=Counter)  # model -> runs
    wrong_model: list[str] = field(default_factory=list)  # descriptions of mismatching runs
    identical_share: dict[tuple[str, str], tuple[int, int]] = field(default_factory=dict)  # pair -> (same, compared)
    thinking_traces: Counter = field(default_factory=Counter)  # (model, gcd) -> runs
    runs_per_model_gcd: Counter = field(default_factory=Counter)
    identical_threshold: float = DEFAULT_IDENTICAL_THRESHOLD

    @property
    def suspicious_pairs(self) -> dict[tuple[str, str], float]:
        return {
            pair: same / compared
            for pair, (same, compared) in self.identical_share.items()
            if compared and same / compared > self.identical_threshold
        }

    @property
    def has_errors(self) -> bool:
        return bool(self.wrong_model or self.suspicious_pairs)


def _gcd(experiment: Experiment) -> bool:
    params = experiment.model_config.llamacpp
    return bool(params and params.grammar_constrained_generation)


def check_generation_integrity(
    experiments: list[Experiment],
    identical_threshold: float = DEFAULT_IDENTICAL_THRESHOLD,
) -> IntegrityReport:
    report = IntegrityReport(identical_threshold=identical_threshold)
    outputs_by_setting: dict[tuple, dict[str, str]] = defaultdict(dict)

    for experiment in experiments:
        config = experiment.model_config
        if config.model_host != ModelHost.LLAMACPP:
            continue

        report.runs += 1
        model = config.model
        gcd = _gcd(experiment)
        report.runs_per_model_gcd[(model, gcd)] += 1

        info = experiment.generation_info
        if not info or "model_path" not in info:
            report.missing_model_info[model] += 1
        elif Path(info["model_path"]).name != Path(config.llamacpp.model_path).name:
            report.wrong_model.append(
                f"{experiment.group_id}/{experiment.run_id}: requested "
                f"{config.llamacpp.model_path}, loaded {info['model_path']}"
            )

        if "<think>" in experiment.generated_diagram:
            report.thinking_traces[(model, gcd)] += 1

        # same prompt settings, only the model differs
        setting = (config.prompt_format, config.few_shot_k, config.grammar_prompting,
                   gcd, config.seed, config.dataset_item)
        outputs_by_setting[setting][model] = experiment.generated_diagram

    pair_counts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for outputs in outputs_by_setting.values():
        for a, b in combinations(sorted(outputs), 2):
            pair_counts[(a, b)][1] += 1
            pair_counts[(a, b)][0] += outputs[a] == outputs[b]
    report.identical_share = {pair: (same, n) for pair, (same, n) in pair_counts.items()}

    return report


def print_report(report: IntegrityReport) -> None:
    print(f"Checked {report.runs} llama.cpp runs (most recent complete run per config).")

    if report.missing_model_info:
        print(f"\nWARNING: {sum(report.missing_model_info.values())} runs do not record which model "
              f"was loaded (generated before model identity was recorded):")
        for model, n in sorted(report.missing_model_info.items()):
            print(f"  {model}: {n}")

    if report.wrong_model:
        print(f"\nERROR: {len(report.wrong_model)} runs were served by a different model file than requested:")
        for line in report.wrong_model[:20]:
            print(f"  {line}")
        if len(report.wrong_model) > 20:
            print(f"  ... and {len(report.wrong_model) - 20} more")

    suspicious = report.suspicious_pairs
    if suspicious:
        print(f"\nERROR: different models produced byte-identical output for more than "
              f"{report.identical_threshold:.0%} of the shared configs:")
        for (a, b), share in sorted(suspicious.items(), key=lambda kv: -kv[1]):
            same, n = report.identical_share[(a, b)]
            print(f"  {a} vs {b}: {same}/{n} ({share:.0%})")

    if report.thinking_traces:
        print("\nWARNING: outputs containing <think> reasoning traces:")
        for (model, gcd), n in sorted(report.thinking_traces.items()):
            total = report.runs_per_model_gcd[(model, gcd)]
            print(f"  {model} (constrained decoding={gcd}): {n}/{total}")

    if not (report.has_errors or report.missing_model_info or report.thinking_traces):
        print("No problems found.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--experiments", type=Path, default=DEFAULT_EXPERIMENT_ROOT,
                        help="Experiment root directory (containing groups/).")
    parser.add_argument("--identical-threshold", type=float, default=DEFAULT_IDENTICAL_THRESHOLD,
                        help="Flag two models if they produce identical output for more than this "
                             "share of the configs they share.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report = check_generation_integrity(load_all_experiments(args.experiments), args.identical_threshold)
    print_report(report)
    sys.exit(1 if report.has_errors else 0)


if __name__ == "__main__":
    main()
