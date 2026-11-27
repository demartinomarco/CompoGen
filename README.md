# CompoGen: Automatic Generation and Evaluation of Component Diagrams

<img src="logo.png" alt="CompoGen logo" width="256">

> Monorepo for the **CompoGen** practical course projec: An AI-powered workbench for generating, verifying, and evaluating PlantUML component diagrams from natural language software specifications.

---

## Overview

**CompoGen** is a full-stack platform designed to explore and evaluate Large Language Models (LLMs) in software architecture modeling. It allows users to generate standardized PlantUML component diagrams from informal requirements using customizable prompting strategies, grammar constraints, and agentic self-correction loops.

The project is split into two primary components:

- **[Backend (`backend/`)](./backend/):** A Python-based service and execution engine (`uml-api`) handling model orchestration (local `llama.cpp` and remote APIs like Gemini, OpenAI, and Mistral), grammar-constrained decoding, evaluation metrics, and agentic workflows.
- **[Frontend (`frontend/`)](./frontend/):** A modern, SvelteKit web application providing an interactive UI for prompt configuration, dataset browsing, real-time diagram rendering, and iteration tracking.

---

## System Architecture

```
                                 ┌─────────────────────────────────────────┐
                                 │            SvelteKit Web UI             │
                                 │              (frontend/)                │
                                 └────────────────────┬────────────────────┘
                                                      │ HTTP / SSE Stream
                                                      ▼
                                 ┌─────────────────────────────────────────┐
                                 │           Python REST API               │
                                 │            `uml-api` backend            │
                                 └────────────────────┬────────────────────┘
                                                      │
                       ┌──────────────────────────────┴──────────────────────────────┐
                       ▼                                                             ▼
         ┌───────────────────────────┐                                 ┌───────────────────────────┐
         │  Direct Inference Engine  │                                 │   Agentic Loop Workflow   │
         └─────────────┬─────────────┘                                 └─────────────┬─────────────┘
                       │                                                             │
                       │ ┌───────────────────────────────────────────────────────────┘
                       │ │ (Iterative loop: Think ➔ Candidate ➔ Tool Check ➔ Refine)
                       ▼ ▼
        ┌───────────────────────────────┐                             ┌───────────────────────────────┐
        │       Model Execution         │                             │       Verification Tools      │
        ├───────────────────────────────┤                             ├───────────────────────────────┤
        │ • Local: Llama.cpp (GCD)      │ ◄─────────────────────────► │ • PlantUML Syntax Checker     │
        │ • Remote: Gemini, GPT, Mistral│                             │ • CodeBLEU / Embedding Eval   │
        └───────────────────────────────┘                             └───────────────────────────────┘
```

---

## Repository Structure

```
.
├── backend/                       # Python core engine & HTTP service
│   ├── src/uml_generator/         # Core package (inference, prompts, evaluations, runners)
│   ├── resources/                 # Datasets (SE II Exams, LiSSA) & Jinja2 prompt templates
│   ├── pyproject.toml             # Python dependencies and entrypoint registration
│   └── README.md                  # Detailed backend documentation
│
└── frontend/                      # SvelteKit interactive web dashboard
    ├── src/
    │   ├── lib/                   # UI components, domain feature modules, and stores
    │   └── routes/                # Pages and server API proxy routes
    ├── package.json               # Node.js dependencies
    └── README.md                  # Detailed frontend documentation
```

---

## Key Features

1. **Dual Generation Pipelines:**
   - **Direct Inference:** Quick, one-shot diagram generation using grammar prompting or token-level Grammar-Constrained Decoding (GCD).
   - **Agentic Loop Mode:** Autonomous reasoning workflow where the LLM produces a candidate diagram, calls execution/validation tools (syntax parsing, metric evaluation), and iteratively refines the diagram until output quality meets criteria or reaches the iteration limit.

2. **Interactive Workbench:**
   - Adjust dataset items, few-shot example counts, system prompts, and decoding rules on the fly.
   - Real-time SSE streaming for step-by-step visibility into agentic reasoning and tool outputs.
   - Dual viewer mode to switch between live rendered SVG diagrams and raw PlantUML code.

3. **Multi-Dimensional Automated Metrics:**
   - **Syntactic:** PlantUML grammar parser rate, CodeBLEU.
   - **Semantic:** Vector embedding similarity (Qwen3-Embedding), LLM-as-a-judge classification.
   - **Structural:** Graph overlap and alignment matching.

---

## Quick Start

### 1. Start the Backend API

Make sure Python ≥ 3.8 is installed, then set up and run the backend service:

```bash
cd backend

# Install the package in editable mode
pip install -e .

# Start the REST API server
uml-api
```

The API server will launch at `http://localhost:8000`.

### 2. Start the Frontend Application

Requirements: Node.js ≥ 18.x

In a new terminal window:

```bash
cd frontend

# Install Node dependencies
npm install

# Create environment configuration
echo "DIAGRAM_API_URL=http://localhost:8000" > .env

# Start the SvelteKit development server
npm run dev
```

Open [http://localhost:5173](http://localhost:5173) in your web browser to access the CompoGen Web App.

---

## Subproject Documentation

For detailed information on configuring specific models, running CLI benchmark suites, or customizing UI components, refer to the individual README files:

- [**Backend Documentation (`backend/README.md`)**](./backend/README.md) — API reference, CLI evaluation tools, calibration scripts, and model configurations.
- [**Frontend Documentation (`frontend/README.md`)**](./frontend/README.md) — SvelteKit architecture, component layout, and UI customization.
