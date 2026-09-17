"""Module to run LLM evaluations using Google Gemini.

This script loads environment variables from a .env file and executes
the LLM evaluation process specifically for the Gemini model host,
using the first base reference index.
"""
from dotenv import load_dotenv

from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations

load_dotenv()
run_llm_evaluations(model_hosts=[ModelHost.GEMINI], base_reference_indexes=[0])
