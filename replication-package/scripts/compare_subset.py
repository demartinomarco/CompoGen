#!/usr/bin/env python3
"""Compare a re-run (subset or full) with the results shipped with the paper, configuration by configuration.

For every generated diagram of the re-run, the shipped diagram of the same configuration (model,
few-shot examples, grammar prompting, grammar-constrained decoding, seed, specification) is looked
up in results.tar.gz, and the two are compared at each stage of the pipeline:

  generation   share of byte-identical raw outputs
  syntax       parse rate of both runs and agreement of the parse/no-parse outcome
  codebleu     differences of the CodeBLEU scores (same diagram pair)
  embedding    differences of the cosine similarities (per embedding model and mode)
  llm judges   agreement of the accept/reject decisions (same judge, mode and reference)

Self-hosted generation is greedy (top_k = 1), so the same model file and llama.cpp build give the same
diagrams; a different GPU/CPU or llama.cpp build can change some of them (floating-point differences
change a token, and the rest of the output follows). Metrics are deterministic given the diagram,
so the metric comparisons are also reported on the identical diagrams only.

Usage: compare_subset.py --run WORK/results --shipped SHIPPED/results [--report comparison.md]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

KEY = ["model", "fs", "gp", "gcd", "seed", "dataset", "item"]


def norm_model(name) -> str:
    return re.sub(r"[-_][Qq]\d\w*$", "", re.sub(r"^[a-z]+__", "", str(name)))


def to_flag(value) -> str:
    text = str(value).strip().lower()
    return {"true": "yes", "1": "yes", "1.0": "yes", "false": "no", "0": "no", "0.0": "no"}.get(text, "na")


def add_key(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["model"] = out["generator model name"].map(norm_model)
    out["fs"] = pd.to_numeric(out["few shot numbers"]).astype(int)
    out["gp"] = out["grammar prompting"].map(to_flag)
    out["gcd"] = out["grammar constrained decoding"].map(to_flag)
    out["seed"] = pd.to_numeric(out["seed"]).astype(int)
    out["dataset"] = out["dataset name"].astype(str)
    out["item"] = out["item name"].astype(str)
    return out


def read(results: Path, name: str) -> pd.DataFrame | None:
    path = results / "generation" / name
    if not path.exists():
        return None
    frame = pd.read_csv(path, low_memory=False)
    return frame if len(frame) else None


def raw_outputs(data_dir: Path) -> pd.DataFrame:
    """Most recent raw output of each run in a results/data (= experiments/groups) folder."""
    rows = []
    for path in data_dir.glob("*/runs/*/*/*/experiment.json"):
        experiment = json.loads(path.read_text(encoding="utf-8"))
        cfg = experiment["model_config"]
        if cfg["model_host"] == "identity":
            continue
        dataset, _, rest = experiment["run_id"].partition("/")
        llamacpp = cfg.get("llamacpp")
        rows.append({
            "model": norm_model(cfg["model"]), "fs": int(cfg["few_shot_k"]),
            "gp": to_flag(cfg["grammar_prompting"]),
            "gcd": to_flag(llamacpp["grammar_constrained_generation"]) if llamacpp else "na",
            "seed": int(cfg["seed"]), "dataset": dataset, "item": re.sub(r"__seed-\d+$", "", rest),
            "date": experiment["date"], "output": experiment.get("generated_diagram") or "",
        })
    frame = pd.DataFrame(rows)
    return frame.sort_values("date").drop_duplicates(KEY, keep="last").drop(columns="date")


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True, help="results/ folder of the re-run")
    parser.add_argument("--shipped", type=Path, required=True, help="results/ folder extracted from results.tar.gz")
    parser.add_argument("--report", type=Path, help="Also write the report to this Markdown file.")
    args = parser.parse_args()

    lines: list[str] = ["# Re-run vs. shipped results", ""]

    def emit(text: str = "") -> None:
        print(text)
        lines.append(text)

    # --- generation ---
    new_out = raw_outputs(args.run / "data")
    old_out = raw_outputs(args.shipped / "data")
    gen = new_out.merge(old_out, on=KEY, suffixes=("_new", "_shipped"), how="left")
    gen["found"] = gen["output_shipped"].notna()
    gen["identical"] = gen["output_new"] == gen["output_shipped"]
    identical_keys = gen.loc[gen["identical"], KEY]
    emit(f"Re-generated diagrams: {len(gen)} ({gen['found'].sum()} with a shipped counterpart)")
    emit("")
    emit("## Generation: identical raw outputs")
    emit("")
    emit("| model | GCD | diagrams | identical |")
    emit("|---|---|---:|---:|")
    for (model, gcd), sub in gen[gen["found"]].groupby(["model", "gcd"]):
        emit(f"| {model} | {gcd} | {len(sub)} | {pct(sub['identical'].mean())} |")
    emit(f"| **all** | | {gen['found'].sum()} | **{pct(gen.loc[gen['found'], 'identical'].mean())}** |")

    def merged(name: str, extra: list[str], value: str, select=None) -> pd.DataFrame | None:
        new, old = read(args.run, name), read(args.shipped, name)
        if new is None or old is None:
            return None
        if select is not None:
            new, old = select(new), select(old)
        new, old = add_key(new), add_key(old)
        for frame in (new, old):
            for column in extra:
                frame[column] = frame[column].astype(str)
        on = KEY + extra
        both = new[on + [value]].merge(old[on + [value]], on=on, suffixes=("_new", "_shipped"))
        same = both.merge(identical_keys, on=KEY)
        return both, same

    # --- syntax ---
    result = merged("eval_syntax_correctness.csv", [], "is syntactically correct")
    if result is not None:
        both, _ = result
        a = both["is syntactically correct_new"].map(to_flag) == "yes"
        b = both["is syntactically correct_shipped"].map(to_flag) == "yes"
        both = both.assign(new=a, shipped=b)
        emit("")
        emit("## Syntax: parse rate")
        emit("")
        emit("| model | diagrams | parse rate (re-run) | parse rate (paper) | same outcome |")
        emit("|---|---:|---:|---:|---:|")
        for model, sub in both.groupby("model"):
            emit(f"| {model} | {len(sub)} | {pct(sub['new'].mean())} | {pct(sub['shipped'].mean())} | "
                 f"{pct((sub['new'] == sub['shipped']).mean())} |")

    # --- continuous metrics ---
    def numeric_report(title: str, name: str, extra: list[str], value: str, group: list[str], select=None):
        result = merged(name, extra, value, select)
        if result is None:
            return
        emit("")
        emit(f"## {title}")
        emit("")
        emit("| " + " | ".join(group) + " | pairs | mean abs. diff. | max abs. diff. | "
             "pairs (identical diagrams) | max abs. diff. (identical diagrams) |")
        emit("|" + "---|" * len(group) + "---:|---:|---:|---:|---:|")
        both, same = result
        for frame in (both, same):
            frame["diff"] = (pd.to_numeric(frame[f"{value}_new"], errors="coerce")
                             - pd.to_numeric(frame[f"{value}_shipped"], errors="coerce")).abs()
        for keys, sub in both.groupby(group):
            keys = keys if isinstance(keys, tuple) else (keys,)
            sub_same = same
            for column, key in zip(group, keys):
                sub_same = sub_same[sub_same[column] == key]
            emit("| " + " | ".join(map(str, keys)) + f" | {len(sub)} | {sub['diff'].mean():.4f} | "
                 f"{sub['diff'].max():.4f} | {len(sub_same)} | "
                 f"{sub_same['diff'].max() if len(sub_same) else float('nan'):.2e} |")

    numeric_report("CodeBLEU (generated vs. reference diagram)", "eval_codebleu_matrix_flat.csv",
                   ["comparison item name", "comparison diagram version"], "codebleu value", ["model"])
    numeric_report("Embedding similarity", "eval_embedding_matrix_flat.csv",
                   ["embedding model name", "mode", "comparison item name", "comparison diagram version"],
                   "cosine similarity value", ["embedding model name", "mode"])

    # --- LLM judges ---
    def llm_select(frame: pd.DataFrame) -> pd.DataFrame:
        frame = frame[frame["generator model name"] != "identity"].copy()
        frame["judge"] = frame["judge model name"].map(norm_model)
        return frame

    result = merged("eval_llm_binary.csv", ["judge", "mode", "comparison diagram version"], "decision", llm_select)
    if result is not None:
        both, same = result
        emit("")
        emit("## LLM judges: accept/reject decisions")
        emit("")
        emit("| judge | mode | judgements | accepted (re-run) | accepted (paper) | agreement | "
             "agreement (identical diagrams) |")
        emit("|---|---|---:|---:|---:|---:|---:|")
        for frame in (both, same):
            frame["new"] = frame["decision_new"].map(to_flag) == "yes"
            frame["old"] = frame["decision_shipped"].map(to_flag) == "yes"
        for (judge, mode), sub in both.groupby(["judge", "mode"]):
            sub_same = same[(same["judge"] == judge) & (same["mode"] == mode)]
            agree_same = pct((sub_same["new"] == sub_same["old"]).mean()) if len(sub_same) else "n/a"
            emit(f"| {judge} | {mode.replace('extrinsinc', 'extrinsic')} | {len(sub)} | {pct(sub['new'].mean())} | "
                 f"{pct(sub['old'].mean())} | {pct((sub['new'] == sub['old']).mean())} | {agree_same} |")

    if args.report:
        args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"\nReport written to {args.report}")


if __name__ == "__main__":
    main()
