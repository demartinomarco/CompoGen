"""
Module for running LLM evaluation calibration using OpenAI models.

This script loads environment variables and initiates the calibration process
for OpenAI model hosts.
"""
from dotenv import load_dotenv

from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_calibration import run_llm_calibrations

load_dotenv()
run_llm_calibrations([ModelHost.OPENAI])
