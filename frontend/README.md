# CompoGen Frontend: Web Interface for Diagram Generation

> SvelteKit web application for interactive generation, configuration, and visualization of UML component diagrams using the CompoGen backend.

## Overview

**CompoGen Frontend** provides an intuitive, interactive user interface for exploring LLM-driven UML component diagram generation. Built with SvelteKit, it interfaces directly with the `uml-api` backend service to provide real-time control over prompt construction, inference parameters, and multi-mode generation pipelines (Direct Inference vs. Agentic Workflows).

---

## Features

- **Input Management:** Select pre-configured specifications from standard benchmark datasets (SE II Exams, LiSSA).
- **Flexible Model Selection:** Choose between locally hosted Llama.cpp models and remote LLM APIs (Gemini, ChatGPT, Mistral).
- **Inference & Prompt Tuning:**
  - **Few-shot control:** Interactive slider to adjust few-shot example counts (0 to 3 pairs).
  - **Grammar Prompting:** Toggle system-level grammar constraints.
  - **Grammar-Constrained Decoding (GCD):** Enforce strict syntax rules at decoding time when using local inference.
- **Generation Pipelines:**
  - **Direct Inference Mode:** One-shot generation.
  - **Agentic Workflow Mode:** Iterative self-correction loop where the model reasons, generates candidate diagrams, calls syntax and metric tools, and refines output up to a configurable iteration limit.
- **Prompt Inspection:** Expandable drawers to inspect full system instructions and dynamic few-shot example pairs in real time.
- **Dual Output Viewer:**
  - **Visualizer Tab:** SVG rendering of the generated PlantUML component diagrams.
  - **Code Tab:** Raw PlantUML source code view.

---

## Tech Stack

- **Framework:** [SvelteKit](https://kit.svelte.dev/)
- **Styling:** [Tailwind CSS](https://tailwindcss.com/)
- **Components:** [Shadcn Svelte](https://www.shadcn-svelte.com/)
- **Icons:** [Lucide Svelte](https://lucide.dev/guide/packages/lucide-svelte)
- **Diagram Rendering:** SVG / PlantUML renderer client integration
- **Language:** TypeScript

---

## Getting Started

### Prerequisites

- **Node.js:** ≥ 18.x
- **npm** or **pnpm** / **yarn**
- Running **CompoGen Backend API** (`uml-api`)

### Installation

1. Clone the repository and navigate into the frontend directory:

```bash
cd frontend
```

2. Install dependencies:

```bash
npm install
```

### Environment Configuration

Create a `.env` file in the root directory specifying the URL of the running `uml-api` backend:

```env
DIAGRAM_API_URL=http://localhost:8000
```

### Development Server

Start the development server with live reload:

```bash
npm run dev
```

Open [http://localhost:5173](http://localhost:5173) in your browser to access the application.

---

## Usage Workflow

1. **Input Setup:** Expand the **Input** drawer to pick a dataset spec or write a custom description.
2. **Configure Settings:**
   - Select your target **Model** from the dropdown.
   - Adjust the **Few-shot examples** count slider.
   - Select the **Generation Pipeline** (_Direct Inference_ or _Agentic Workflow_).
   - If using _Agentic Workflow_, configure the **Max iterations** ceiling.
3. **Inspect Prompt:** Click **View System Instructions** or **View Few-Shot Examples** in the workspace header to view exact prompts sent to the LLM.
4. **Generate:** Click **Generate**. The real-time status indicator will update (`RUNNING` ➔ `DONE`).
5. **Inspect Output:** Toggle between **Visualizer** to view the diagram render and **Code** to inspect or copy the raw PlantUML code.

---

## Building for Production

To create an optimized production build:

```bash
npm run build
```

Preview the production build locally:

```bash
npm run preview
```

---

## Repository Structure

```
src/
├── lib/
│   ├── components/ui/             # Standard UI primitives (shadcn/svelte: button, card, select, slider, etc.)
│   ├── data/                      # Fallback mock data and example agentic execution traces
│   ├── features/
│   │   └── diagram-generation/    # Domain-specific feature module
│   │       ├── api/               # API client methods for diagram generation and catalogs
│   │       ├── components/        # Feature components (InputCard, SettingsCard, OutputCard, AgenticOutputView)
│   │       ├── data/              # Example data and response
│   │       ├── utils/             # SSE stream handling and agentic response parsers
│   │       └── types.ts           # Domain-level TypeScript definitions
│   └── utils.ts                   # Shared UI utilities (Tailwind class merging, formatting)
├── routes/
│   ├── api/diagrams/              # SvelteKit server endpoints & API proxies (generate, render, datasets, models)
│   ├── +layout.svelte             # Root layout wrapper
│   ├── +page.svelte               # Main application workspace / control panel view
│   └── layout.css                 # Global CSS and Tailwind directives
├── app.d.ts                       # SvelteKit global type definitions
└── app.html                       # HTML base page template
```

---

## Related Projects

- **[CompoGen Backend](../backend):** Python service running `uml-api`, model orchestration, and evaluation pipeline.
