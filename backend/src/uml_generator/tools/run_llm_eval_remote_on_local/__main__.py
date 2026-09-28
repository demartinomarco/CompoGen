"""Remote LLM judges (Gemini, OpenAI, Mistral) on the self-hosted (llama.cpp) generations only.

For re-judging regenerated local diagrams without re-judging (and paying again for) the remote
generations in the same experiments folder. Same settings as run_llm_eval_gemini/_chatgpt/_mistral.
Results are stored as they arrive, so the tool can be stopped and restarted without losing work.
"""

import argparse

from dotenv import load_dotenv

from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations

REMOTE_JUDGES = {"gemini": ModelHost.GEMINI, "openai": ModelHost.OPENAI, "mistral": ModelHost.MISTRAL}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--judges", nargs="+", choices=list(REMOTE_JUDGES), default=list(REMOTE_JUDGES),
                        help="Remote judges to run, one after the other (default: all).")
    parser.add_argument("--n-jobs", type=int, default=8,
                        help="Concurrent requests per judge (rate limits are handled by the clients).")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    load_dotenv()
    for judge in args.judges:
        run_llm_evaluations(model_hosts=[REMOTE_JUDGES[judge]], base_reference_indexes=[0],
                            generator_hosts=[ModelHost.LLAMACPP], n_jobs=args.n_jobs)


if __name__ == "__main__":
    main()
