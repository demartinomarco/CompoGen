# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

UML Generator — a research system (Bachelor thesis, KIT) that generates UML component diagrams from natural language specifications using LLMs, then evaluates them against reference diagrams using multiple metrics (syntax, graph similarity, semantic evaluation, embeddings).

## Commands

```bash
# Install
pip install -e .

# Run experiments
uml-experiment                # single experiment (console script)
uml-grid-experiment           # parameter grid sweep

# Run evaluation
uml-evaluate                  # single evaluation

# Tests
python -m pytest tests/
```

These console scripts are defined in `setup.py` and map to modules under `src/uml_generator/tools/`.

## Architecture

**Pipeline**: Natural language spec → LLM (with few-shot examples + optional grammar constraints) → PlantUML component diagram → multi-metric evaluation against reference diagrams.

### Core (`src/uml_generator/core/`)
- `uml_generator.py` — Generation pipeline: loads prompts/examples, calls LLM provider, saves results
- `uml_evaluator.py` — Evaluation pipeline: runs syntax check, graph similarity, semantic eval, embedding metrics
- `data_loader.py` — `Experiment` and `ChatTemplateExample` dataclasses; dataset loading; JSONL template parsing

### LLM Providers (`src/uml_generator/llm_providers/`)
Abstract base `LLMQuery` with retry logic. Implementations: `local_model.py` (HuggingFace), `ollama.py`, `llama_cpp_model.py` (grammar-constrained), `remote/openai.py`, `remote/mistral.py`, `remote/gemini.py`.

### Evaluation (`src/uml_generator/evalutation/`)
Note: folder name has a typo ("evalutation" not "evaluation").
- `plantuml_parser.py` + `plantuml_parser/` — Custom PlantUML parser producing `Graph` (adjacency matrix + component names)
- `graph_similarity.py` — Graph isomorphism matching via `isographs`, with optional embedding-based name masking
- `code_embedding.py` — `sentence-transformers` for semantic comparison

### Tools (`src/uml_generator/tools/`)
CLI entry points for experiments and evaluations. `_grid_common.py` provides shared job orchestration (SHA1-based job IDs, JSONL registry, CSV status tracking).

### Utils (`src/uml_generator/utils/`)
- `config.py` — Dynaconf-based config loading from `resources/configs/settings.toml` with CLI overrides
- `chat_message.py` — Message protocol (system/user/assistant roles) with Jinja2 template rendering
- `logger.py` — Structured logging with RFC 3339 timestamps

## Configuration

Primary config: `resources/configs/settings.toml` (evaluation overrides in `settings.eval.toml`). Key sections: `[FewShot]` (example selection mode/count), `[LLM]` (model host, grammar settings, inference targets), `[Evaluation]` (which metrics to run).

Prompts are Jinja2 templates in `resources/configs/generation/` and `resources/configs/evaluation/`. Grammar rules for constrained generation live in `plantuml_component_diagram.gbnf`.

## Data Layout

- `resources/datasets/polimi/` — 13 reference specs (2020–2024), each with `system_specifications.txt` and `component_diagram.txt`
- `experiments/` — Generated outputs organized by RFC 3339 timestamp
- `evaluations/` — Evaluation results organized by RFC 3339 timestamp
