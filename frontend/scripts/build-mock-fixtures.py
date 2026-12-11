"""Builds the JSON fixtures of the frontend mock gateway from the backend sources.

Run from the repository root with the project venv (no network, no .env needed):

    COMPOGEN_ENV_FILE=/dev/null COMPOGEN_MODEL_DISCOVERY=0 \
        .venv/bin/python frontend/scripts/build-mock-fixtures.py

Writes frontend/src/lib/server/mock/fixtures/{capabilities,metrics,items}.json:
- capabilities: GET /v1/capabilities from the static model overlay (all models marked available),
- metrics: GET /v1/metrics (metric registry with the default judge/embedding model),
- items: dataset items (spec + base diagrams; items without a v1 base diagram also get their
  shuffle_rename variant so the Evaluate demo has a reference) from backend/resources/data.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from uml_generator.domains.capabilities import get_catalog  # noqa: E402
from uml_generator.domains.constraints import capabilities_response  # noqa: E402
from uml_generator.domains.contracts.evaluation import metrics_catalog  # noqa: E402

OUT = ROOT / "frontend" / "src" / "lib" / "server" / "mock" / "fixtures"
DATA = ROOT / "backend" / "resources" / "data"
DATASET_TITLES = {"se2_exams": "SE II exam", "lissa": "LiSSA"}


def dump(name: str, payload: object) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=1, ensure_ascii=False) + "\n"
    (OUT / f"{name}.json").write_text(text, encoding="utf-8")


def capabilities() -> dict:
    caps = capabilities_response(get_catalog()).model_dump(mode="json")
    for model in caps["models"]:
        model["available"] = True
    if caps.get("catalog_status"):
        caps["catalog_status"]["message"] = "Mock catalog (static overlay)."
    for default in (caps.get("defaults") or {}).values():
        default["available"] = True
        default["message"] = None
    return caps


def items() -> list[dict]:
    domains: dict[tuple[str, str], str] = {}
    with (DATA / "overview.csv").open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            domains.setdefault((row["source_dataset"], row["sample_id"]), row["application_domain"])
    result = []
    for dataset_dir in sorted(p for p in DATA.iterdir() if p.is_dir()):
        for item_dir in sorted(p for p in dataset_dir.iterdir() if p.is_dir()):
            spec = (item_dir / "system_specifications.txt").read_text(encoding="utf-8").strip()
            diagrams = []
            base_indices = []
            for puml in sorted((item_dir / "diagrams").glob("component_*_base.puml")):
                index = int(re.match(r"component_(\d+)_base", puml.stem).group(1))
                base_indices.append(index)
                content = puml.read_text(encoding="utf-8").strip()
                diagrams.append({"diagram_id": f"v{index}_base", "content": content})
            # Items without a v1 base diagram (LiSSA) also carry their shuffle_rename variant,
            # so the Evaluate demo has a reference diagram (the frontend falls back to it
            # when no v1 is present).
            if 1 not in base_indices:
                for puml in sorted((item_dir / "diagrams").glob("component_*_shuffle_rename.puml")):
                    index = int(re.match(r"component_(\d+)_shuffle_rename", puml.stem).group(1))
                    if index not in base_indices:
                        continue
                    content = puml.read_text(encoding="utf-8").strip()
                    diagrams.append({"diagram_id": f"v{index}_shuffle_rename", "content": content})
            dataset, item = dataset_dir.name, item_dir.name
            label = item
            if re.fullmatch(r"\d{8}", item):
                label = f"{item[:4]}-{item[4:6]}-{item[6:]}"
            domain = domains.get((dataset, item))
            title = f"{DATASET_TITLES.get(dataset, dataset)} {label}"
            if domain:
                title += f" ({domain})"
            result.append({
                "item_id": f"{dataset}_{item}",
                "dataset": dataset,
                "title": title,
                "specification": spec,
                "diagrams": diagrams,
            })
    return result


if __name__ == "__main__":
    caps = capabilities()
    dump("capabilities", caps)
    defaults = caps.get("defaults") or {}
    judge = (defaults.get("judge") or {}).get("model")
    embedding = (defaults.get("embedding") or {}).get("model")
    catalog = metrics_catalog(judge_model=judge, embedding_model=embedding)
    dump("metrics", catalog.model_dump(mode="json"))
    dump("items", items())
    print(f"Fixtures written to {OUT}")
