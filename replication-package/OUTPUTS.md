# Where each result of the paper comes from

Paths are relative to the `results/` folder: the one inside `backend/results.tar.gz` (as shipped), or
the one Level 1 recomputes (`work/level1/results/`, see [README.md](README.md)). All files in
`results/icsa2027/` are written by `backend/notebooks/icsa2027_analysis.py` (A) or
`backend/notebooks/icsa2027_human_evaluation.py` (H); the calibration files in `results/evaluation/` by
`backend/notebooks/calibration.ipynb` (C); the text-complexity files in `results/data_analysis/` by
`backend/notebooks/data_analysis.ipynb` (D).

## Tables and figures

| Paper element | Content | File(s) | By |
|---|---|---|---|
| Fig. 1 (pipelines) | Generation and evaluation pipeline | drawing; code in `backend/src/uml_generator/` (see `backend/README.md`) | – |
| Table "Evaluation metrics" (`tab:evaluation_metrics`) | Calibrated F1 on the expert diagrams, selection with F1 ≥ 0.7 | `icsa2027/calibration_selection.csv` (from `evaluation/calibration_results.csv`) | A (C) |
| Table "Structural indicators" (`tab:heuristics_catalogue`) | Catalogue of the architecture heuristics | definitions in `backend/src/uml_generator/evalutation/heuristics.py` | – |
| Table "Data overview" (`tab:data_overview`) | System subjects and reference diagrams | `backend/resources/data/` (SE II exams, LiSSA) | – |
| Table "Data statistics" (`tab:data_stats`) | Specification text complexity; size and structure of the reference diagrams | `data_analysis/text_complexity.csv`, `icsa2027/data_diagram_complexity.csv` | D, A |
| Table "Selected LLMs" (`tab:llm-generation`) | Models and their settings | `backend/src/uml_generator/presets/generation/{llama_cpp,remote_runner}.py`, [`models.tsv`](models.tsv) | – |
| Fig. "RQ1" (`fig:rq1-eval`) | π_valid, judge-based and embedding-based shares per model, 95% CIs | `icsa2027/rq1_effectiveness_column.pdf` (also `rq1_effectiveness.pdf`); data `icsa2027/rq1_effectiveness.csv` | A |
| RQ1 text | Per family / per dataset estimates, robustness checks, judge agreement | `icsa2027/rq1_effectiveness_family.csv`, `rq1_effectiveness_dataset.csv`, `robustness_family_judges.csv`, `robustness_strict_judge.csv`, `judge_agreement.csv`, `summary.json` | A |
| Fig. "RQ2" (`fig:rq4-eval`) | π_valid, parse rate and generation time per configuration choice | `icsa2027/rq2_configuration.pdf`; data `rq2_configuration.csv`, `rq3_time_configuration.csv` | A |
| RQ2 text | Few-shot and GCD effects per family | `icsa2027/rq2_fewshot_family.csv`, `rq2_gcd_family.csv` | A |
| Fig. "RQ3" (`fig:rq3-eval`) | Generation time per diagram and model | `icsa2027/rq3_time_column.pdf` (also `rq3_time.pdf`, `rq3_time_speed.pdf`); data `rq3_time.csv`, `rq3_time_fewshot_breakdown.csv` | A |
| Table "RQ4" (`tab:heuristics`) | Structural indicators of reference and generated diagrams | `icsa2027/rq4_heuristics.csv` | A |
| RQ4 text | Size ratios, guideline violations, indicators vs. acceptance, orphans | `icsa2027/rq4_size_ratio.csv`, `rq4_guideline_violations.csv`, `rq4_heuristics_by_acceptance.csv`, `rq4_elements_vs_connections.csv`, `rq4_acceptance_by_orphans*.csv` | A |
| RQ5 text | Human preferences, agreement (Fleiss' κ), position bias, connectivity, judges vs. humans | `icsa2027/human_eval_summary.csv`, `human_eval_per_comparison.csv`, `human_eval_participants.csv`, `human_eval_by_family.csv`, `human_eval_by_dataset.csv`, `human_eval_canaries.csv`, `human_eval_connectivity.csv`, `human_eval_vs_judges.csv`, `human_eval_answers_long.csv` | H |

## Inputs of the analysis

| File | Content | Produced by |
|---|---|---|
| `data/<group>/runs/<dataset>/<item>__seed-<s>/<time>/` | Raw generation runs: prompt, raw model output, configuration, model file identity | generation (`pipeline.py` stage `generate`) |
| `generation/eval_syntax_correctness.csv` | Parse result and error of every generated diagram | `syntax`, exported by `scripts/export_results.py` |
| `generation/eval_codebleu_matrix_flat.csv` | CodeBLEU of every generated diagram against every reference diagram of its dataset | `codebleu` → export |
| `generation/eval_embedding_matrix_flat.csv` | Cosine similarity (Qwen3-Embedding-4B/8B) to specifications (intrinsic) and reference diagrams (extrinsic) | `embedding` → export |
| `generation/eval_graph_similarity_flat.csv` | Structural graph similarity (not used in the paper) | `graph` → export |
| `generation/eval_llm_binary.csv` | Accept/reject decision of every LLM judge (mode `extrinsinc` [sic] = extrinsic) | `llm` → export |
| `generation/eval_heuristics.csv`, `eval_heuristics_groundtruth.csv` | Architecture heuristics of generated and reference diagrams | export (computed from the diagrams) |
| `generation/gen_timing.csv` | Generation time per diagram (gaps between consecutive completions per host) | export (from `experiments/plan.jsonl`) |
| `generation/gen_log.csv`, `eval_log.csv`, `eval_timing.csv` | Logs of the original runs (not read by the analysis) | original runs only |
| `evaluation/evaluation_*_calibration.tar*` | Raw calibration evaluations (metrics and judges on expert diagrams and their variants) | `calibration` → export |
| `evaluation/calibration_*.csv` | Thresholds, TPR/FPR and F1 of every metric variant (k-fold, bootstrap) | C |
| `data_analysis/text_complexity*.csv` | Readability measures of the specifications | `backend/notebooks/data_analysis.ipynb`, text-complexity section (recomputed by Level 1) |
| `survey/survey_*_responses_*.csv` | LimeSurvey export of the human evaluation (8 participants) | human study (used as shipped) |
