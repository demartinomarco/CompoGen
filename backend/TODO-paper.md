# TODO: paper update to the consolidated results of 2026-10-06

How to proceed with the paper is still to be discussed. This file lists what changes and explains the new results.

All numbers below come from the current `results/` (one consistent run, consolidated 2026-10-06) and the notebooks `visualizations.ipynb`, `calibration.ipynb` and `human_evaluation.ipynb`. Superseded data is in the private backup, not in the repository.

π is the Rogan–Gladen corrected proportion of correct diagrams. Per-model values are averaged over all configurations, seeds and datasets.

## 1. What changed and why

- [ ] **Self-hosted models: every result changes.**
  - The earlier local runs all came from one model: the llama.cpp client of April 2026 loaded Qwen3-4B once and reused it for all ten model names.
  - All local runs were regenerated with the fixed client. Every table, figure and claim about local models, model size, model family or pre-trained vs. instruction-tuned must be redone.
- [ ] **Gemini:** both generator and judge are now `gemini-3.1-flash-lite` (was `gemini-3-flash-preview`). Update the model list, Gemini's effectiveness and cost numbers, the judge description and the judge calibration.
- [ ] **Mistral** (`mistral-large-2512`) is a generator and judges only its own diagrams. Access to the API tier for judging everything was not available; say so if the judge set is described.
- [ ] **Embedding similarity** is now computed on the extracted diagram (`@startuml … @enduml`), like the other metrics.
  - Before, it used the raw model output, including markdown fences, explanations and continued prompt text.
  - All embedding values changed; describe this in the method.
- [ ] **Cross-specification CodeBLEU and embedding values:** the export tool used to transpose the comparison matrices (fixed).
  - Same-specification values were never affected.
  - Check whether the paper uses any cross-specification comparison.

## 2. Method section

- [ ] **Model list:**
  - Cloud: `gemini-3.1-flash-lite`, `gpt-5.2-2025-12-11`, `mistral-large-2512`
  - Qwen3: 4B, 8B, 14B, 32B (Q4_K_M)
  - Gemma3-IT: 4B, 12B, 27B (q4_0)
  - Gemma3-PT: 4B, 12B, 27B (q4_0)
- [ ] **Local generation set-up:**
  - llama.cpp state is reset before every generation.
  - Generation is greedy (`top_k=1`). The seed only selects the few-shot examples, so the zero-shot configurations of the 5 seeds use identical prompts. The zero-shot spread across seeds is therefore not sampling variance.
- [ ] **Output extraction:** state that it keeps `@startuml … @enduml` and discards the rest.
  - Text-completion (PT) models often keep writing after the diagram, e.g. continuing the specification text. The extraction handles this.
  - 5 of 680 Qwen3-14B runs without constrained decoding contain `<think>` traces.
- [ ] **LLM judges (state explicitly):**
  - Gemini and GPT-5.2 judge every diagram.
  - Mistral judges only its own diagrams.
  - Each local model judges its own diagrams.
  - The largest model of each local family also judges the smaller models of that family.
  - Remote judges compare with the first expert diagram only; local judges compare with all expert versions.
- [ ] **Timing:**
  - Generation time is the gap between consecutive completions on the same host; gaps over 5 minutes are dropped as pauses.
  - The first run of each host has no duration, so 15,636 of 15,640 runs are timed.
  - Evaluation timings now also include the remote models' configurations.
- [ ] **New metric — generation speed:**
  - Defined as output characters per second: the length of the full raw output, including text after the diagram, divided by the generation time.
  - Token counts were not recorded, so characters are the only output-size measure available.
  - Mention that characters per token differ between tokenizers, so speed compares models only roughly across families.

## 3. Calibration

- [ ] Update the calibration table and replace the figure with `results/evaluation/calibration_f1_barplot.pdf`.
- [ ] **Gemini judge** (`gemini-3.1-flash-lite`): F1 0.907 intrinsic / 0.959 extrinsic.
- [ ] **Intrinsic embedding** is now calibrated as specification vs. diagram; before, a diagram was compared with itself, which is meaningless.
  - Qwen3-Embedding-4B: threshold 0.453, F1 0.850
  - Qwen3-Embedding-8B: threshold 0.459, F1 0.783
- [ ] **Stale duplicate results removed** (only the most recent result per calibration run is kept). This changed:
  - extrinsic embedding 4B: threshold 0.641, F1 0.745
  - extrinsic embedding 8B: F1 0.658
  - structural similarity: threshold 0.483, F1 0.587
- **Note for the text:**
  - Structural similarity is precise but misses many correct diagrams (TPR 0.53, FPR 0.05).
  - CodeBLEU barely separates correct from incorrect diagrams (TPR 0.57, FPR 0.39). Its F1 is the lowest; say this when CodeBLEU results are discussed.

## 4. RQ2 — Effectiveness (`results/generation/rq2_effectiveness.pdf`)

- [ ] Replace the figure. It is now organised by model family (Cloud | Qwen3 | Gemma3-IT | Gemma3-PT) with dashed separators, instead of a Cloud / Self-Hosted split. Each family is ordered by size.
- [ ] Rewrite the results text. Mean π over the metrics:

  | Family | Model | π mean | π LLM | Parse rate |
  |---|---|---:|---:|---:|
  | Cloud | Gemini 3.1 Flash-Lite | 0.60 | 0.51 | 0.83 |
  | Cloud | GPT-5.2 | 0.75 | 0.65 | 0.85 |
  | Cloud | Mistral Large | 0.70 | 0.68 | 0.83 |
  | Qwen3 | 4B / 8B / 14B / 32B | 0.44 / 0.64 / 0.61 / 0.53 | 0.28 / 0.58 / 0.65 / 0.48 | 0.68 / 0.90 / 0.87 / 0.76 |
  | Gemma3-IT | 4B / 12B / 27B | 0.41 / 0.55 / 0.58 | 0.37 / 0.55 / 0.59 | 0.58 / 0.75 / 0.81 |
  | Gemma3-PT | 4B / 12B / 27B | 0.36 / 0.47 / 0.41 | 0.09 / 0.32 / 0.14 | 0.70 / 0.77 / 0.78 |

- **Notes to explain the results:**
  - **GPT-5.2 and Mistral Large are the most effective.** The best local models (Qwen3-8B and Qwen3-14B) match Gemini 3.1 Flash-Lite. Gemini is the cheapest and fastest cloud model, not the most capable.
  - **Bigger is not always better within Qwen3.** π peaks at 8B–14B, and Qwen3-32B is worse than 8B. Its parse rate also drops (0.76 vs 0.90), so many of its failures are syntactically broken outputs, not wrong models. Worth a sentence and possibly an example.
  - **Gemma3-IT improves steadily with size** (0.41 → 0.55 → 0.58).
  - **Gemma3-PT is the weakest family at every size**, and the LLM judges reject most of its diagrams (π LLM 0.09–0.32).
    - Pre-trained models are not trained to follow instructions. They only produce a diagram when the few-shot examples show the pattern; without examples they mostly continue the text.
    - The 12B > 27B inversion in PT has no obvious cause. Report it as observed rather than explain it.
  - **The metrics disagree in level but mostly agree in ranking.**
    - Embedding π is high for almost everyone (0.75–0.99), because it rewards topical similarity.
    - CodeBLEU π is low for almost everyone, consistent with its weak calibration.
    - The LLM judge and structural similarity spread the models the most.

## 5. RQ3 — Cost (`rq3_cost.pdf`, `rq3_cost_speed.pdf`, `rq3_cost_time_speed.pdf`)

- [ ] Replace the cost figure. Three versions now exist, all organised by model family; choose one for the paper:
  - `rq3_cost.pdf`: per-item generation time. The axis is capped at 10 s; Mistral's bar is clipped and labelled (14.4 s).
  - `rq3_cost_speed.pdf`: generation speed (characters/s).
  - `rq3_cost_time_speed.pdf`: both, stacked with a shared model axis. This is the most informative: time alone mixes model speed with how much each model writes.
- [ ] Rewrite the results text:

  | Model | Time per item (s) | Speed (chars/s) |
  |---|---:|---:|
  | Gemini 3.1 Flash-Lite | 1.4 | 506 |
  | GPT-5.2 | 6.6 | 258 |
  | Mistral Large | 14.4 | 99 |
  | Qwen3 4B / 8B / 14B / 32B | 2.8 / 3.3 / 4.3 / 7.6 | 707 / 527 / 383 / 206 |
  | Gemma3-IT 4B / 12B / 27B | 3.1 / 4.4 / 6.1 | 415 / 242 / 139 |
  | Gemma3-PT 4B / 12B / 27B | 4.7 / 6.2 / 8.5 | 530 / 296 / 183 |

- **Notes to explain the results:**
  - **Within each family, time grows and speed falls with size, as expected.** Across families, time is not comparable by size alone: a Gemma model is slower than a Qwen3 model of similar size (e.g. Gemma3-IT-4B 415 vs Qwen3-4B 707 chars/s).
  - **Gemma3-PT is faster per character than Gemma3-IT but takes longer per item**, because pre-trained models write much more. They often continue writing after the diagram, and that text counts in the time.
  - **Gemini 3.1 Flash-Lite is the fastest per item (1.4 s)** and at the speed of a small local model.
  - **Mistral Large is the slowest by far.** It is slow per character (99 chars/s) and also writes long answers.
  - **Cloud times include network and queueing**, and local times depend on the server's GPU. State the hardware, and that cloud times are wall-clock times under the providers' load at the time of the runs.

## 6. RQ4 — Configuration (`results/generation/rq4_configuration.pdf`)

- [ ] Replace the figure.
  - The old "Model Size" panel mixed families in size buckets, which made <5B models look slower than 5–10B models: the <5B bucket contains Gemma models, which are slower per character than Qwen3.
  - It is now three panels, one per local family (Qwen3 4/8/14/32B, Gemma3-IT 4/12/27B, Gemma3-PT 4/12/27B). Cloud models are excluded from the size panels; their sizes are unknown.
  - The time axis is capped at 10 s.
- [ ] Rewrite the results text. Means over all configurations (π mean / generation time):
  - **Few-shot count 0 / 1 / 2 / 3:** π 0.36 / 0.55 / 0.58 / 0.61; time 6.5 / 4.7 / 5.1 / 5.2 s
  - **Grammar prompting No / Yes:** π 0.51 / 0.54; parse rate 0.72 / 0.82; time 5.5 / 5.3 s
  - **Grammar-constrained decoding (local only) No / Yes:** π 0.46 / 0.54; parse rate 0.61 / 0.91; time 4.1 / 6.1 s
  - **Pre-trained vs. instruction-tuned (Gemma only):** π 0.41 / 0.52; time 6.4 / 4.5 s
- **Notes to explain the results:**
  - **One example is the big step.** Zero-shot is clearly worst (π 0.36, parse rate 0.42); one example almost doubles the parse rate (0.86). Further examples give smaller gains.
  - **Why zero-shot is slower than one-shot** (6.5 vs 4.7 s): without an example, models write longer answers, not slower ones.
    - Chat models (Mistral, Gemma-IT) add explanations around the diagram.
    - Pre-trained models continue the text.
    - Mistral Large goes from about 9 s to about 19 s per item at zero-shot.
    - Speed in chars/s is actually slightly higher at zero-shot (local: 405 vs 368). The extra time is extra output.
  - **Grammar prompting helps validity (+9 pp parse rate) at no time cost**, but barely changes π.
  - **Grammar-constrained decoding gives the largest validity gain** (parse rate 0.61 → 0.91, π +8 pp). It costs about 50% more time per item: local speed drops from 578 to 147 chars/s, because every token is checked against the grammar.
    - None of the `<think>` traces occur with constrained decoding.
  - **Size per family:** see the RQ2 notes (Qwen3 peaks at 8–14B, Gemma3-IT grows with size, Gemma3-PT stays low). Time grows with size in every family.

## 7. LLM judges: disagreement and self-preference

- [ ] **Judge disagreement** (threat to validity, or a harder calibration set):
  - In extrinsic mode, `gemini-3.1-flash-lite` accepts about 98% of generated diagrams, GPT-5.2 about 2–3%, although both calibrate well (Gemini extrinsic TPR 0.99, FPR 0.006).
  - The calibration's negatives are diagrams of *other* specifications, which are easy to reject. The calibration therefore does not show which judge is right on plausible same-specification diagrams.
  - The π values of the LLM metric depend strongly on the judge mix; say which judges are averaged.
- [ ] **Self-preference analysis** (`results/generation/llm_self_preference.pdf`), if reported. Self-preference is computed as (judge − reference judge) on the judge's own diagrams minus the same gap on a baseline's diagrams, in percentage points with bootstrap CIs.
  - **Gemini favours its own diagrams intrinsically:** +10 pp, CI [2, 19]. Extrinsically there is no significant effect (+2 pp).
  - **GPT-5.2 cannot be tested.** Its reference judge (Gemini) accepts almost everything, so the gaps reflect Gemini's leniency rather than GPT's preference (the +36 pp and +15 pp are not interpretable).
  - **Local judges show no self-preference.** Qwen3-32B is even slightly stricter with its own diagrams (−11 pp intrinsic, CI [−16, −6]).
  - If the paper says that local judges gave identical outputs, drop it: that came from the single-model bug.

## 8. Human evaluation

- [ ] Describe the regenerated set in `resources/human_evaluation/` (seed 42, 12 main + 2 canary triplets). Selection:
  - Metric variants with calibrated F1 ≥ 0.7 are used.
  - Scores are binarized at the calibrated thresholds and averaged per metric group.
  - Unanimous acceptance is required; self-judgements are counted.
  - Diagrams that do not parse are excluded.
- 4,603 high-performing candidates.
- Canaries:
  - `20210113` (manual)
  - `20220124` (gemma-3-12b-it vs gemma-3-4b-it)

## 9. Threats to validity (additions)

- [ ] Judge disagreement and the easy negatives in the calibration set (section 7).
- [ ] The Mistral judge covers only its own diagrams.
- [ ] Speed is in characters, not tokens; tokenizers differ.
- [ ] Cloud timings depend on provider load; local timings depend on the hardware.
- [ ] Greedy decoding: seeds vary only the few-shot examples, so zero-shot results have no seed variance.

## 10. Anonymity (before submission)

- [ ] The dataset label is `se2_exams` everywhere.
- [ ] Item `se2_exams/20220701` (human-evaluation triplet 08) names the institution in its specification.
- [ ] 6 local runs mention the institution in model-written text outside the diagram.
- [ ] Check figures, tables and examples quoted in the paper.
