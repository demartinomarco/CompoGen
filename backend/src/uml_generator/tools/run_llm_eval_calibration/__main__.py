from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_calibration import run_llm_calibrations

run_llm_calibrations([ModelHost.LLAMACPP])
