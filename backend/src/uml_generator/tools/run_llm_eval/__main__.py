from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations

run_llm_evaluations([ModelHost.LLAMACPP])
