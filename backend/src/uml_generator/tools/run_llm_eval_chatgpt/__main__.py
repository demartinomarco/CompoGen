"""Module for running LLM evaluations using ChatGPT.

This script initializes environment variables and executes the LLM evaluation
process for the OpenAI model host, using the first base reference index.
"""
from dotenv import load_dotenv

from uml_generator.domains.models import ModelHost
from uml_generator.presets.evaluation.llm_evaluator import run_llm_evaluations

load_dotenv()
run_llm_evaluations(model_hosts=[ModelHost.OPENAI], base_reference_indexes=[0])
