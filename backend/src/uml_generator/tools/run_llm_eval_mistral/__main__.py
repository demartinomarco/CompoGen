"""
Module for running LLM evaluations using the Mistral model.

This module serves as the entry point for executing LLM-based evaluations
specifically targeted at the Mistral model host, using a predefined
set of reference indexes.
"""
from dotenv import load_dotenv

from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations

load_dotenv()
run_llm_evaluations(model_hosts=[ModelHost.MISTRAL], base_reference_indexes=[0])
