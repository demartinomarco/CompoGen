"""
Script to run LLM evaluation calibration specifically for Gemini models.

This module initializes environment variables and triggers the calibration
process for the Gemini model host.
"""
from dotenv import load_dotenv

from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_calibration import run_llm_calibrations

load_dotenv()
run_llm_calibrations([ModelHost.GEMINI])
