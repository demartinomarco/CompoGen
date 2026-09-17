"""Module to execute LLM evaluations for specific model hosts.

This script serves as the entry point for running the LLM evaluation suite,
specifically targeting the LlamaCPP model host.
"""
from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations

run_llm_evaluations([ModelHost.LLAMACPP])
