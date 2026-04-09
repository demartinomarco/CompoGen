# Copilot Instructions for UML Generator

## Setup and Installation

Install the package in development mode with:
```bash
pip install -e .
```

This reads dependencies from `src/requirements.txt` and registers console scripts for the main tools.

## Build and Test

**Run all tests:**
```bash
python -m pytest tests/
```

**Run a single test file:**
```bash
python -m pytest tests/graph_similarity_test.py
```

**Run a specific test:**
```bash
python -m pytest tests/graph_similarity_test.py::TestGraphSimilarity::test_method_name
```

Tests use Python's `unittest` framework. Test files are in the `tests/` directory with `_test.py` suffix.

## Console Scripts

Three main entry points are defined in `setup.py`:

- `uml-experiment` – Run a single UML generation experiment
- `uml-grid-experiment` – Run a parameter grid sweep across multiple configurations
- `uml-evaluate` – Run evaluation of generated diagrams

All scripts are defined in `src/uml_generator/tools/` under corresponding subdirectories.

## Project Architecture

**Pipeline Overview:**
Natural language spec → LLM (with few-shot examples + optional grammar constraints) → PlantUML component diagram → multi-metric evaluation against reference diagrams.

### Core Modules

- **`src/uml_generator/core/`**
  - `uml_generator.py` – Orchestrates the generation pipeline: loads prompts/examples, calls LLM provider, saves results
  - `uml_evaluator.py` – Orchestrates evaluation: runs syntax check, graph similarity, semantic eval, embedding metrics
  - `data_loader.py` – Dataclasses (`Experiment`, `ChatTemplateExample`), dataset loading, JSONL template parsing

### LLM Providers

- **`src/uml_generator/llm_providers/`**
  - Abstract base class `LLMQuery` with built-in retry logic
  - Implementations: `local_model.py` (HuggingFace), `ollama.py`, `llama_cpp_model.py` (grammar-constrained), `remote/openai.py`, `remote/mistral.py`, `remote/gemini.py`
  - Each provider implements the same interface for consistency across local and remote models

### Evaluation Metrics

- **`src/uml_generator/evalutation/`** (Note: folder name has typo "evalutation")
  - `plantuml_parser.py` + `plantuml_parser/` – Custom PlantUML parser producing `Graph` objects (adjacency matrix + component names)
  - `graph_similarity.py` – Graph isomorphism matching via `isographs` library, with optional embedding-based name masking
  - `code_embedding.py` – Semantic comparison using `sentence-transformers`

### Tools and CLI

- **`src/uml_generator/tools/`**
  - CLI entry points for experiments and evaluations
  - `_grid_common.py` – Shared job orchestration (SHA1-based job IDs, JSONL registry, CSV status tracking)

### Configuration and Utilities

- **`src/uml_generator/utils/`**
  - `config.py` – Dynaconf-based config loading from `resources/configs/settings.toml` with CLI overrides
  - `chat_message.py` – Message protocol (system/user/assistant roles) with Jinja2 template rendering
  - `logger.py` – Structured logging with RFC 3339 timestamps

## Configuration

- **Primary config:** `resources/configs/settings.toml`
- **Evaluation-specific overrides:** `resources/configs/settings.eval.toml`
- **Key sections:** `[FewShot]` (example selection), `[LLM]` (model host, grammar, inference targets), `[Evaluation]` (which metrics to run)
- **Prompts:** Jinja2 templates in `resources/configs/generation/` and `resources/configs/evaluation/`
- **Grammar rules:** `src/grammar.gnbf` for constrained PlantUML generation

## Data Organization

- **Reference specs:** `resources/datasets/polimi/` – 13 reference specs (2020–2024), each with `system_specifications.txt` and `component_diagram.txt`
- **Experiment outputs:** `experiments/` – Organized by RFC 3339 timestamp
- **Evaluation results:** `evaluations/` – Organized by RFC 3339 timestamp

## Key Conventions

- **File naming:** Module files use snake_case; test files use `_test.py` suffix (e.g., `graph_similarity_test.py`)
- **JSONL registry:** Grid experiments use SHA1-based job IDs to track outputs and status in CSV format
- **Timestamps:** RFC 3339 format used throughout for reproducibility and sorting
- **Graph representation:** Adjacency matrices (2D lists) paired with component name lists for graph operations
- **LLM interface:** All providers implement `LLMQuery` base class; configuration drives which provider is used at runtime
- **Template variables:** Prompts use Jinja2 `{{ variable }}` syntax for dynamic content injection
