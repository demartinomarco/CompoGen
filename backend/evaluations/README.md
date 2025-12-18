# Evaluations Folder Structure and JSON Schema (v1.0)

This folder contains the results of evaluation runs performed on generated UML component diagrams.
Each evaluation corresponds to a single execution of the evaluation pipeline and may evaluate
multiple runs of experiments.

---

## Evaluations Folder Structure

The `evaluations/` directory is organized by **evaluation run timestamp**.

Each evaluation run is stored in a subfolder named using the **RFC 3339 timestamp format**:

`YYYY-MM-DDTHH:MM:SS±HH:MM`

### Example
```
evaluations/
└── 2025-12-18T11:16:35+01:00/
```

The timestamp represents the start time of the evaluation run and includes the timezone offset.

---

## Internal Structure of an Evaluation Run

Each evaluation run folder contains:

```
evaluations/
└── 2025-12-18T11:16:35+01:00/
    ├── evaluation_results.json
    └── settings.toml
```


### Files

- **evaluation_results.json**  
  Stores the evaluation results for all experiments evaluated in this run.

- **settings.toml**  
  Stores the configuration used for this evaluation run (e.g. enabled checks, masks, date filters).
  Settings are intentionally kept separate from the results to avoid duplication and to allow
  reproducibility.

---

## Dataset and Experiment Matching

Each evaluation run evaluates experiments generated from the `experiments/` folder.
Experiments are matched to dataset entries using a shared identifier (e.g. `polimi/20200904`).

This identifier corresponds to the relative path of the dataset entry and is stored as
`experiment_id` in the results file.

---

## JSON Example – Version 1.0

```json
{
  "schema_version": "1.0",
  "results": [
    {
      "experiment_id": "polimi/20200904",
      "metrics": {
        "graph_similarity": 0.92
      },
      "checks": {
        "syntax_correct": true
      }
    }
  ]
}
```
