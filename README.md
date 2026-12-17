# CompoGen — ICSA 2027 replication package

Replication package of the paper

> **Beyond the Boxes: Evaluating Responsibility Allocation in Architecture View Synthesis**
> 24th IEEE International Conference on Software Architecture (ICSA 2027), research track.

CompoGen generates UML component diagrams (PlantUML) from natural-language specifications with large
language models and evaluates them with syntactic, semantic and structural metrics, calibrated LLM
judges and architecture heuristics. This repository contains the code, the datasets, the raw outputs of
the study and the analysis that produces every table and figure of the paper.

## Where to start

| You want to… | Read |
|---|---|
| **Evaluate the artifact** (reproduce the paper, re-run experiments) | [`replication-package/README.md`](replication-package/README.md) |
| Install it (Docker or native) and test the installation | [`replication-package/INSTALL.md`](replication-package/INSTALL.md) |
| Use the Docker images | [`docker/README.md`](docker/README.md) |
| Re-run the whole study (hardware, cost, stages) | [`replication-package/FULL_RERUN.md`](replication-package/FULL_RERUN.md) |
| Find the file behind a table or figure of the paper | [`replication-package/OUTPUTS.md`](replication-package/OUTPUTS.md) |
| Reuse the tool: code structure, datasets, metrics, CLI tools | [`backend/README.md`](backend/README.md) |

Quick start (Docker, ~1 minute after the image is built):

```bash
docker/run.sh cpu replication-package/scripts/reproduce_analysis.sh
```

## Repository layout

```
backend/                 the CompoGen Python package (uml_generator), datasets, notebooks, results.tar.gz
  resources/data/        datasets: SE II exams (13 specifications) and LiSSA (4 systems)
  src/uml_generator/     generation, evaluation, calibration code and CLI tools
  notebooks/             analysis notebooks (icsa2027_*.py produce the paper's tables and figures)
  results.tar.gz         raw outputs of the study (15,640 diagrams, all evaluations, survey export)
replication-package/     replication guide and scripts (download models, reproduce, re-run, compare)
docker/                  Docker images (CPU and CUDA) of the replication environment
```
