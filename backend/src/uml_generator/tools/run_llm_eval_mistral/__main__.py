from dotenv import load_dotenv

from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations

load_dotenv()
run_llm_evaluations(model_hosts=[ModelHost.MISTRAL], base_reference_indexes=[0])
