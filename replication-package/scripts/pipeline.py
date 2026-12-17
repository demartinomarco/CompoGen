#!/usr/bin/env python3
"""Run the CompoGen ICSA 2027 pipeline (generation -> evaluation -> calibration -> export -> analysis)
in a self-contained working directory.

Two profiles:

  subset  (Level 2) a small grid with small self-hosted models, every evaluation stage that applies,
          self-judging LLM evaluation, export to the results layout and a comparison with the
          shipped results for the same configurations. No API keys needed. < 1 h on a GPU.
  full    (Level 3) the complete study: 10 self-hosted models + 3 API models, 17 specifications,
          5 seeds, all prompt settings, every evaluator and calibration, then the paper analysis.

Every option of the subset grid can be overridden (--local-models, --remote-models, --items,
--seeds, --few-shots, ...). The study code is used unchanged: generation goes through
presets/generation/{llama_cpp,remote_runner}.py with a configuration filter, evaluation through the
presets/evaluation modules, so a run of the subset is a slice of the full grid (same group/run ids,
same prompts, same decoding parameters).

The working directory holds ./experiments, ./evaluations, ./results and symlinks to the dataset
(./resources -> backend/resources) and to the model files (./models -> --models-dir). All runs are
resumable: re-running the same command skips completed generations and LLM judgements.
Each stage runs in its own process, so GPU memory is released between stages.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
PACKAGE = SCRIPTS.parent
REPO = PACKAGE.parent
BACKEND = REPO / "backend"
WORK_ROOT = Path(os.environ.get("COMPOGEN_WORK_DIR", PACKAGE / "work"))

LOCAL_MODELS = [
    "Qwen3-4B-Q4_K_M", "Qwen3-8B-Q4_K_M", "Qwen3-14B-Q4_K_M", "Qwen3-32B-Q4_K_M",
    "gemma-3-4b-pt-q4_0", "gemma-3-12b-pt-q4_0", "gemma-3-27b-pt-q4_0",
    "gemma-3-4b-it-q4_0", "gemma-3-12b-it-q4_0", "gemma-3-27b-it-q4_0",
]
REMOTE_MODELS = {"openai": "gpt-5.2-2025-12-11", "gemini": "gemini-3.1-flash-lite", "mistral": "mistral-large-2512"}
EMBEDDING_MODELS = ["Qwen/Qwen3-Embedding-4B", "Qwen/Qwen3-Embedding-8B"]
LOCAL_JUDGES = ["gemma-3-27b-it-q4_0", "gemma-3-27b-pt-q4_0", "Qwen3-32B-Q4_K_M"]  # biggest model per family
ALL_SEEDS = [21, 23, 5, 28, 96]

PROFILES = {
    "subset": dict(
        local_models=["Qwen3-4B-Q4_K_M", "gemma-3-4b-it-q4_0"],
        remote_models=[],
        items=["se2_exams/20200904", "se2_exams/20210113", "lissa/bbb"],
        seeds=[21],
        few_shots=[0, 2],
        embedding_models=["Qwen/Qwen3-Embedding-4B"],
        judges=["self"],
        stages=["generate", "check", "syntax", "codebleu", "embedding", "llm", "export", "compare"],
    ),
    "full": dict(
        local_models=LOCAL_MODELS,
        remote_models=list(REMOTE_MODELS),
        items=None,  # all 17 specifications
        seeds=ALL_SEEDS,
        few_shots=[0, 1, 2, 3],
        embedding_models=EMBEDDING_MODELS,
        judges=["study"],
        stages=["generate", "identity", "check", "syntax", "codebleu", "embedding", "graph", "llm",
                "calibration", "export", "analysis"],
    ),
}
ALL_STAGES = ["generate", "identity", "check", "syntax", "codebleu", "embedding", "graph", "llm",
              "calibration", "export", "analysis", "compare"]


# ---------- working directory ----------

def prepare_workdir(args: argparse.Namespace) -> None:
    work = args.workdir
    work.mkdir(parents=True, exist_ok=True)
    link(work / "resources", BACKEND / "resources")
    models = args.models_dir.resolve()
    models.mkdir(parents=True, exist_ok=True)
    link(work / "models", models)
    (work / "pipeline_args.json").write_text(json.dumps(
        {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()}, indent=2))


def link(path: Path, target: Path) -> None:
    if path.is_symlink():
        if path.resolve() == target.resolve():
            return
        path.unlink()
    elif path.exists():
        return  # a real directory provided by the user
    path.symlink_to(target, target_is_directory=True)


def load_env(args: argparse.Namespace) -> None:
    from dotenv import load_dotenv

    candidates = [os.environ.get("COMPOGEN_ENV_FILE"), args.workdir / ".env", REPO / ".env"]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            load_dotenv(candidate)
            return


def shipped_results() -> Path:
    """The results of the paper, extracted once from backend/results.tar.gz."""
    target = WORK_ROOT / "shipped"
    if not (target / "results").is_dir():
        print(f"Extracting backend/results.tar.gz into {target} ...", flush=True)
        target.mkdir(parents=True, exist_ok=True)
        with tarfile.open(BACKEND / "results.tar.gz") as tar:
            tar.extractall(target, filter="data")
    return target / "results"


# ---------- grid filter ----------

def config_filter(args: argparse.Namespace):
    remote = {REMOTE_MODELS[name] for name in args.remote_models}
    local = set(args.local_models)
    items = set(args.items) if args.items else None

    def accept(cfg) -> bool:
        gcd = cfg.llamacpp.grammar_constrained_generation if cfg.llamacpp else None
        return (
            (cfg.model in local or cfg.model in remote)
            and (items is None or cfg.dataset_item in items)
            and cfg.seed in args.seeds
            and cfg.few_shot_k in args.few_shots
            and int(cfg.grammar_prompting) in args.grammar_prompting
            and (gcd is None or int(bool(gcd)) in args.gcd)
        )

    return accept


def check_models(args: argparse.Namespace) -> None:
    needed = list(args.local_models) if "generate" in args.stages else []
    family_judges = "llm" in args.stages and ({"study", "family"} & set(args.judges))
    if family_judges or "calibration" in args.stages:
        needed += LOCAL_JUDGES
    missing = sorted({m for m in needed if not (args.workdir / "models" / f"{m}.gguf").is_file()})
    if missing:
        sys.exit(f"Missing model files in {args.models_dir}: {missing}\n"
                 f"Download them with: replication-package/scripts/download_models.sh {' '.join(missing)}")


# ---------- stages (each runs in its own process, cwd = workdir) ----------

def stage_generate(args):
    from uml_generator.domains.models import ModelHost
    from uml_generator.presets.generation.llama_cpp import run_llama_cpp_experiments
    from uml_generator.presets.generation.remote_runner import run_remote_experiments

    accept = config_filter(args)
    if args.local_models:
        run_llama_cpp_experiments(config_filter=accept)
    if args.remote_models:
        run_remote_experiments([ModelHost(name) for name in args.remote_models], config_filter=accept)


def stage_identity(args):
    # the dataset diagrams as "generations" of a pseudo-model: input of the calibration stages
    from uml_generator.presets.generation.identity import run_identity_experiments

    run_identity_experiments()


def stage_check(args):
    from uml_generator.storage.experiment_store import load_all_experiments
    from uml_generator.tools.check_generation_integrity.__main__ import check_generation_integrity, print_report

    report = check_generation_integrity(load_all_experiments(Path("experiments")))
    print_report(report)
    if report.has_errors or report.missing_model_info:
        sys.exit("Generation check failed: fix the problems above before evaluating.")


def stage_syntax(args):
    from uml_generator.presets.evaluation.syntax_check import run_syntax_check

    run_syntax_check()


def stage_codebleu(args):
    from uml_generator.presets.evaluation.code_bleu_matrix import compute_codebleu_matrices

    compute_codebleu_matrices()


def cuda_available() -> bool:
    try:
        import torch

        return torch.cuda.is_available()
    except Exception:
        return False


def stage_embedding(args):
    if not cuda_available() and not args.force_embeddings:
        print("No CUDA GPU: skipping the embedding metrics (the embedding models are loaded in 4 bit with "
              "bitsandbytes, which needs an NVIDIA GPU). Use --force-embeddings to try anyway.")
        return
    from uml_generator.evalutation.code_embedding import CodeEmbedding
    from uml_generator.presets.evaluation.embedding_matrix import run_embedding_matrix
    from uml_generator.presets.evaluation.matrix_common import EVALUATION_MATRIX_SPECS

    for model in args.embedding_models:  # same loop as compute_embedding_matrices, restricted to the chosen models
        embedder = CodeEmbedding(model)
        for spec in EVALUATION_MATRIX_SPECS:
            run_embedding_matrix(matrix_spec=spec, embedding_model=model, embedder=embedder)


def stage_graph(args):
    if not cuda_available() and not args.force_embeddings:
        print("No CUDA GPU: skipping graph similarity (its node matching uses the 4-bit embedding model).")
        return
    from uml_generator.presets.evaluation.graph_similarity import run_graph_similarity
    from uml_generator.presets.evaluation.graph_similarity_mask import compute_graph_similarity_masks

    compute_graph_similarity_masks()  # graph similarity reads these masks
    run_graph_similarity()


def stage_llm(args):
    from dataclasses import replace

    from uml_generator.domains.models import ModelHost
    from uml_generator.presets.evaluation.llm_evaluator import (
        LLMEvaluationPreparator,
        _judged_experiment_filter,
        build_llm_evaluator,
        discover_evaluator_specs,
        make_evaluator_name,
        run_llm_evaluations,
    )
    from uml_generator.runners.evaluation_runner import run_evaluation

    if args.judges == ["study"]:
        # exactly the study's judge tools: tools/run_llm_eval, run_llm_eval_{gemini,chatgpt,mistral}
        run_llm_evaluations([ModelHost.LLAMACPP])
        for name in args.remote_judges or args.remote_models:
            run_llm_evaluations(model_hosts=[ModelHost(name)], base_reference_indexes=[0])
        return

    # a subset of the local judges: same evaluator names and settings as run_llm_evaluations
    judged = _judged_experiment_filter(None)
    for spec in discover_evaluator_specs(model_hosts=[ModelHost.LLAMACPP]):
        use_self = "self" in args.judges and spec.self_eval
        use_family = "family" in args.judges and spec.family is not None
        if not (use_self or use_family):
            continue
        spec = replace(spec, self_eval=use_self, family=spec.family if use_family else None, remote_eval_all=False)
        run_evaluation(
            filter=judged,
            preparator=LLMEvaluationPreparator(spec),
            evaluator_name=make_evaluator_name(spec),
            evaluator=build_llm_evaluator(spec),
            skip_completed=True,
            n_jobs=1,
        )
    for name in args.remote_judges:
        run_llm_evaluations(model_hosts=[ModelHost(name)], base_reference_indexes=[0])


def stage_calibration(args):
    # = backend/script/run_calibration.sh (identity experiments come from the 'identity' stage)
    from uml_generator.domains.models import ModelHost
    from uml_generator.presets.evaluation.codebleu_calibration import compute_codebleu_calibration_matrices
    from uml_generator.presets.evaluation.embedding_calibration import compute_embedding_calibration_matrices
    from uml_generator.presets.evaluation.graph_similarity_calibration import (
        compute_graph_similarity_calibration_matrices,
    )
    from uml_generator.presets.evaluation.graph_similarity_calibration_mask import (
        compute_graph_similarity_calibration_masks,
    )
    from uml_generator.presets.evaluation.llm_calibration import run_llm_calibrations

    compute_codebleu_calibration_matrices()
    compute_embedding_calibration_matrices()
    run_llm_calibrations([ModelHost.LLAMACPP])
    for name in args.remote_judges or args.remote_models:
        run_llm_calibrations([ModelHost(name)])
    compute_graph_similarity_calibration_masks()
    compute_graph_similarity_calibration_matrices()


def stage_export(args):
    run([sys.executable, str(SCRIPTS / "export_results.py")], cwd=args.workdir)


def stage_analysis(args):
    """Paper analysis on the re-generated results (full profile)."""
    work = args.workdir
    results = work / "results"
    shipped = shipped_results()
    # input that is not re-generated: the human-evaluation survey export (human data)
    for folder in ("survey",):
        if not (results / folder).exists():
            shutil.copytree(shipped / folder, results / folder)
    if not any((results / "evaluation").glob("evaluation_*_calibration.tar*")):
        print("No calibration evaluations in this run: using the shipped calibration archives.")
        for archive in (shipped / "evaluation").glob("evaluation_*_calibration.tar*"):
            shutil.copy2(archive, results / "evaluation" / archive.name)
    notebooks = work / "notebooks"
    notebooks.mkdir(exist_ok=True)
    for name in ("calibration.ipynb", "data_analysis.ipynb", "icsa2027_analysis.py", "icsa2027_human_evaluation.py"):
        shutil.copy2(BACKEND / "notebooks" / name, notebooks / name)
        # data_analysis: text complexity only; its embedding cross-similarity section is exploratory
        stop = ["--stop-at", "Cross-Similarity Analysis"] if name == "data_analysis.ipynb" else []
        run([sys.executable, str(SCRIPTS / "run_notebook.py"), str(notebooks / name), *stop], cwd=notebooks)
    print(f"\nPaper outputs: {results / 'icsa2027'}\n"
          f"Compare with the paper's: python {SCRIPTS / 'compare_results.py'} "
          f"{shipped / 'icsa2027'} {results / 'icsa2027'}  (differences are expected: LLM outputs vary)")


def stage_compare(args):
    run([sys.executable, str(SCRIPTS / "compare_subset.py"), "--run", str(args.workdir / "results"),
         "--shipped", str(shipped_results()), "--report", str(args.workdir / "comparison.md")], cwd=args.workdir)


STAGE_FUNCTIONS = {name: globals()[f"stage_{name}"] for name in ALL_STAGES}


def run(command: list[str], cwd: Path) -> None:
    result = subprocess.run(command, cwd=cwd, env={**os.environ, "PYTHONUNBUFFERED": "1"})
    if result.returncode != 0:
        sys.exit(f"Command failed ({result.returncode}): {' '.join(command)}")


# ---------- CLI ----------

def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    parser.add_argument("--profile", choices=PROFILES, default="subset")
    parser.add_argument("--workdir", type=Path, help="Working directory (default: $COMPOGEN_WORK_DIR/<profile>, else replication-package/work/<profile>).")
    parser.add_argument("--models-dir", type=Path, default=Path(os.environ.get("COMPOGEN_MODELS_DIR", PACKAGE / "models")),
                        help="Directory with the GGUF files (default: $COMPOGEN_MODELS_DIR or replication-package/models).")
    parser.add_argument("--stages", nargs="+", choices=ALL_STAGES, help="Stages to run, in pipeline order.")
    parser.add_argument("--skip", nargs="+", choices=ALL_STAGES, default=[], help="Stages to leave out.")
    parser.add_argument("--local-models", nargs="*", choices=LOCAL_MODELS)
    parser.add_argument("--remote-models", nargs="*", choices=list(REMOTE_MODELS),
                        help="API models to generate with (need API keys in .env).")
    parser.add_argument("--items", nargs="+", help="Dataset items, e.g. se2_exams/20200904 lissa/bbb.")
    parser.add_argument("--seeds", nargs="+", type=int)
    parser.add_argument("--few-shots", nargs="+", type=int)
    parser.add_argument("--grammar-prompting", nargs="+", type=int, choices=[0, 1], default=[0, 1])
    parser.add_argument("--gcd", nargs="+", type=int, choices=[0, 1], default=[0, 1],
                        help="Grammar-constrained decoding settings (self-hosted models only).")
    parser.add_argument("--embedding-models", nargs="+", choices=EMBEDDING_MODELS)
    parser.add_argument("--judges", nargs="+", choices=["study", "self", "family"],
                        help="'study': all judges of the paper; 'self': each local model judges its own "
                             "diagrams; 'family': the biggest model of each family judges the family.")
    parser.add_argument("--remote-judges", nargs="*", choices=list(REMOTE_MODELS), default=[],
                        help="API judges to add (default with --judges study: the --remote-models).")
    parser.add_argument("--force-embeddings", action="store_true", help="Run the embedding stages without a GPU.")
    parser.add_argument("--_stage", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    defaults = PROFILES[args.profile]
    for name, value in defaults.items():
        if getattr(args, name, None) is None:
            setattr(args, name, value)
    args.stages = [s for s in ALL_STAGES if s in args.stages and s not in args.skip]
    if args.workdir is None:
        args.workdir = WORK_ROOT / args.profile
    args.workdir = args.workdir.resolve()
    args.models_dir = args.models_dir.resolve()
    return args


def main() -> None:
    args = parse_args()
    if args._stage:  # child process: run one stage
        os.chdir(args.workdir)
        load_env(args)
        STAGE_FUNCTIONS[args._stage](args)
        return

    prepare_workdir(args)
    if {"generate", "llm", "calibration"} & set(args.stages):
        check_models(args)
    print(f"Profile {args.profile}, working directory {args.workdir}\nStages: {' '.join(args.stages)}", flush=True)
    timings = []
    for stage in args.stages:
        print(f"\n===== {stage} =====", flush=True)
        start = time.time()
        run([sys.executable, str(Path(__file__).resolve()), *sys.argv[1:], "--_stage", stage], cwd=args.workdir)
        timings.append((stage, time.time() - start))
    print("\nStage durations:")
    for stage, seconds in timings:
        print(f"  {stage:<12} {seconds / 60:7.1f} min")
    print(f"  {'total':<12} {sum(s for _, s in timings) / 60:7.1f} min")


if __name__ == "__main__":
    main()
