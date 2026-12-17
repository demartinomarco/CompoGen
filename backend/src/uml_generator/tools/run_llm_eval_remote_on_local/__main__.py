"""Remote LLM judges (Gemini, OpenAI, Mistral) on the self-hosted (llama.cpp) generations only.

For re-judging regenerated local diagrams without re-judging (and paying again for) the remote
generations in the same experiments folder. Same settings as run_llm_eval_gemini/_chatgpt/_mistral.
"""

from uml_generator.env import load_project_env

from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations

REMOTE_JUDGES = [ModelHost.GEMINI, ModelHost.OPENAI, ModelHost.MISTRAL]


def main() -> None:
    load_project_env()
    for judge in REMOTE_JUDGES:
        run_llm_evaluations(model_hosts=[judge], base_reference_indexes=[0], generator_hosts=[ModelHost.LLAMACPP])


if __name__ == "__main__":
    main()
