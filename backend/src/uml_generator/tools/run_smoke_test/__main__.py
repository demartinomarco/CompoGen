"""Small end-to-end run of the pipeline on a subset of models, items and configurations.

Generates with a few local (llama.cpp) models and Mistral, checks the generations, runs every
evaluation stage (LLM judges: local models and Mistral only, so Gemini and OpenAI are never
called) and exports the results to CSV. Meant to verify a setup before the full runs.

The runners use ./experiments and ./evaluations relative to the working directory, so run this
from a separate checkout of the repository (with ./models and .env available there), not from
the directory holding the real experiments.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from uml_generator.env import load_project_env

from uml_generator.domains.models import ModelConfig, ModelHost

DEFAULT_LOCAL_MODELS = ["Qwen3-4B-Q4_K_M", "Qwen3-14B-Q4_K_M", "gemma-3-4b-pt-q4_0", "gemma-3-4b-it-q4_0"]
DEFAULT_ITEMS = ["se2_exams/20200904", "se2_exams/20210113", "lissa/bbb"]
DEFAULT_SEEDS = [21]
DEFAULT_FEW_SHOTS = [0, 2]
REMOTE_MODEL = "mistral-large-2512"

STAGES = ["generate", "check", "syntax", "embedding", "codebleu", "graph", "llm", "export"]
EXPERIMENT_ROOT = Path("experiments")
EVALUATION_ROOT = Path("evaluations")


def make_config_filter(args: argparse.Namespace):
    def accept(cfg: ModelConfig) -> bool:
        return (
            cfg.model in args.local_models + [REMOTE_MODEL]
            and cfg.dataset_item in args.items
            and cfg.seed in args.seeds
            and cfg.few_shot_k in args.few_shots
        )

    return accept


def check_isolated(args: argparse.Namespace) -> None:
    """Refuse to run next to experiments that are not part of this smoke test."""
    groups_dir = EXPERIMENT_ROOT / "groups"
    if not groups_dir.is_dir():
        return
    allowed = tuple(f"llamacpp__{m}__" for m in args.local_models) + (f"mistral__{REMOTE_MODEL}__",)
    foreign = sorted(g.name for g in groups_dir.iterdir() if g.is_dir() and not g.name.startswith(allowed))
    if foreign:
        sys.exit(f"{groups_dir.resolve()} already contains experiments outside this smoke test "
                 f"(e.g. {foreign[:3]}). Run the smoke test from a separate checkout.")


def stage_generate(args: argparse.Namespace) -> None:
    from uml_generator.presets.generation.llama_cpp import run_llama_cpp_experiments
    from uml_generator.presets.generation.remote_runner import run_remote_experiments

    config_filter = make_config_filter(args)
    run_llama_cpp_experiments(config_filter=config_filter)
    if not args.skip_mistral:
        run_remote_experiments([ModelHost.MISTRAL], config_filter=config_filter)


def stage_check(args: argparse.Namespace) -> None:
    from uml_generator.storage.experiment_store import load_all_experiments
    from uml_generator.tools.check_generation_integrity.__main__ import (
        check_generation_integrity,
        print_report,
    )

    report = check_generation_integrity(load_all_experiments(EXPERIMENT_ROOT))
    print_report(report)
    if report.has_errors or report.missing_model_info:
        sys.exit("Generation check failed: fix the problems above before evaluating.")


def stage_syntax(args: argparse.Namespace) -> None:
    from uml_generator.presets.evaluation.syntax_check import run_syntax_check

    run_syntax_check()


def stage_embedding(args: argparse.Namespace) -> None:
    from uml_generator.presets.evaluation.embedding_matrix import compute_embedding_matrices

    compute_embedding_matrices()


def stage_codebleu(args: argparse.Namespace) -> None:
    from uml_generator.presets.evaluation.code_bleu_matrix import compute_codebleu_matrices

    compute_codebleu_matrices()


def stage_graph(args: argparse.Namespace) -> None:
    from uml_generator.presets.evaluation.graph_similarity import run_graph_similarity
    from uml_generator.presets.evaluation.graph_similarity_mask import compute_graph_similarity_masks

    compute_graph_similarity_masks()  # graph similarity reads these masks
    run_graph_similarity()


def stage_llm(args: argparse.Namespace) -> None:
    from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations

    # same settings as tools/run_llm_eval and tools/run_llm_eval_mistral
    run_llm_evaluations([ModelHost.LLAMACPP])
    if not args.skip_mistral:
        run_llm_evaluations(model_hosts=[ModelHost.MISTRAL], base_reference_indexes=[0])


def stage_export(args: argparse.Namespace) -> None:
    from uml_generator.tools.extract_eval.__main__ import aggregate_evaluations, write_csv

    rows, columns, _ = aggregate_evaluations(experiment_root=EXPERIMENT_ROOT, evaluation_root=EVALUATION_ROOT)
    write_csv(args.output, rows, columns)
    print(f"Wrote {len(rows)} rows to {args.output}")


STAGE_FUNCTIONS = {name: globals()[f"stage_{name}"] for name in STAGES}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--local-models", nargs="+", default=DEFAULT_LOCAL_MODELS)
    parser.add_argument("--items", nargs="+", default=DEFAULT_ITEMS, help="Dataset item ids (dataset/item).")
    parser.add_argument("--seeds", nargs="+", type=int, default=DEFAULT_SEEDS)
    parser.add_argument("--few-shots", nargs="+", type=int, default=DEFAULT_FEW_SHOTS)
    parser.add_argument("--skip-mistral", action="store_true", help="Do not call the Mistral API at all.")
    parser.add_argument("--stages", nargs="+", choices=STAGES, default=STAGES,
                        help="Stages to run, in pipeline order (default: all).")
    parser.add_argument("--output", type=Path, default=Path("smoke_eval.csv"))
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    load_project_env()
    check_isolated(args)

    for stage in STAGES:
        if stage in args.stages:
            print(f"\n===== smoke test: {stage} =====", flush=True)
            STAGE_FUNCTIONS[stage](args)

    print("\nSmoke test finished.")


if __name__ == "__main__":
    main()
