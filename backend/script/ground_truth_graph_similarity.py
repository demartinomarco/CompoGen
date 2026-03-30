#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import logging
import math
import os
from pathlib import Path

import torch
from isographs import discretize_hungarian_with_slack

from uml_generator.evalutation.graph_similarity import GraphSimilarity
from uml_generator.evalutation.plantuml_extractor import PlantUMLExtractor
from uml_generator.evalutation.plantuml_parser import Graph, Parser


def load_ground_truth_graphs(datasets_root: str) -> tuple[list[str], list[Graph]]:
    """
    Recursively loads all dataset ground-truth diagrams from folders containing:
      - component_diagram.txt
      - system_specifications.txt

    Returns:
      names  = ["polimi/20200904", ...]
      graphs = parsed Graph objects in the same order
    """
    root = Path(datasets_root)
    names: list[str] = []
    graphs: list[Graph] = []

    logging.info("Loading diagrams from %s", root)

    for current_root, _dirs, files in os.walk(root):
        if "component_diagram.txt" not in files or "system_specifications.txt" not in files:
            continue

        current_path = Path(current_root)
        rel_name = str(current_path.relative_to(root)).replace("\\", "/")
        diagram_path = current_path / "component_diagram.txt"

        text = diagram_path.read_text(encoding="utf-8").strip()
        if not text:
            logging.warning("Skipping empty diagram: %s", rel_name)
            continue

        cleaned = PlantUMLExtractor.extract(text)
        graph = Parser(text=cleaned).parse().to_graph()

        names.append(rel_name)
        graphs.append(graph)

    order = sorted(range(len(names)), key=lambda i: names[i])
    names = [names[i] for i in order]
    graphs = [graphs[i] for i in order]

    logging.info("Loaded %d diagrams", len(names))
    return names, graphs


def compute_full_similarity_matrices(
    names: list[str],
    graphs: list[Graph],
    use_name_prior: bool,
) -> tuple[list[list[float]], list[list[float]]]:
    """
    Computes the full NxN pairwise matrices:
      - projection_matrix_similarity
      - greedy_matched_fraction
    """
    n = len(graphs)
    gs = GraphSimilarity(mask=use_name_prior)

    proj_matrix = [[math.nan for _ in range(n)] for _ in range(n)]
    greedy_matrix = [[math.nan for _ in range(n)] for _ in range(n)]

    for i in range(n):
        for j in range(i, n):
            A = graphs[i]
            B = graphs[j]

            try:
                mask_soft: torch.Tensor | None = None
                if use_name_prior:
                    m = len(B.adjacency_matrix)
                    nA = len(A.adjacency_matrix)
                    mask_soft = gs.compute_mask(A, B, m=m, n=nA)

                proj_sim, W_soft = gs.compute_pair_similarity(A, B, mask_soft=mask_soft)

                proj_matrix[i][j] = float(proj_sim)
                proj_matrix[j][i] = float(proj_sim)

                logging.info(
                    "[%d/%d, %d/%d] %s vs %s -> proj=%.6f",
                    i + 1,
                    n,
                    j + 1,
                    n,
                    names[i],
                    names[j],
                    proj_sim
                )

            except Exception as e:
                logging.exception("Failed for pair (%s, %s): %s", names[i], names[j], e)

    return proj_matrix, greedy_matrix


def write_csv_matrix(path: str, names: list[str], matrix: list[list[float]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["data_id", *names])
        for name, row in zip(names, matrix):
            writer.writerow([name, *row])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--datasets-root",
        required=True,
        help="Path to dataset root, e.g. resources/datasets",
    )
    ap.add_argument(
        "--mask",
        action="store_true",
        help="Use name-based soft prior in graph matching",
    )
    ap.add_argument(
        "--out-prefix",
        default="ground_truth_graph_similarity",
        help="Prefix for output CSV files",
    )
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    names, graphs = load_ground_truth_graphs(args.datasets_root)

    proj_matrix, greedy_matrix = compute_full_similarity_matrices(
        names=names,
        graphs=graphs,
        use_name_prior=args.mask,
    )

    proj_csv = f"{args.out_prefix}__projection_matrix_similarity.csv"
    greedy_csv = f"{args.out_prefix}__greedy_matched_fraction.csv"

    write_csv_matrix(proj_csv, names, proj_matrix)
    write_csv_matrix(greedy_csv, names, greedy_matrix)

    logging.info("Saved projection matrix similarity CSV to %s", proj_csv)
    logging.info("Saved greedy matched fraction CSV to %s", greedy_csv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())