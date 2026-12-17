"""Threshold calibration of the continuous metrics (k-fold CV + bootstrap), ported from ``notebooks/calibration.ipynb``.

The ICSA thresholds in ``results/evaluation/calibration_*.csv`` were fitted by the calibration notebook on the
matrices written by the calibration presets (``presets/evaluation/*_calibration.py``). This module is the
same code as a library, so the recalibration CLI (``tools/run_remote_calibration``) fits new backends exactly
like ICSA did. ``tests/m3_calibration_fit_test.py`` checks that it reproduces the stored ICSA thresholds from
the stored matrices.

Pair building (matrix → (score, label)):

- intrinsic (spec text vs. diagram role): every entry; label 1 iff the spec and the diagram are the same item;
- extrinsic (diagram role vs. another role): square matrices use the diagonal (label 1) and the strict upper
  triangle (label 0); rectangular ones label entry (i, j) by item equality.
Shuffle roles and same-role matrices are excluded (shuffled diagrams are the base diagram reordered).

Fit: 5-fold CV (shuffled, seed 42); on each training fold, 500 bootstrap resamples each pick the threshold
closest to (precision, recall) = (1, 1) on the PR curve; the fold threshold is their median, the final
threshold the median of the fold thresholds. Rates are out-of-fold (each pair predicted with the threshold
of the fold that did not see it).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np

K_FOLDS = 5
N_BOOTSTRAP = 500
RANDOM_STATE = 42


def matrix_to_pairs_full(matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """All N×N entries: diagonal = 1, off-diagonal = 0, NaN filtered."""
    n = matrix.shape[0]
    y_true = np.eye(n).ravel().astype(int)
    y_score = matrix.ravel()
    valid = ~np.isnan(y_score)
    return y_score[valid], y_true[valid]


def matrix_to_pairs_intrinsic(matrix, gen_names, ref_names=None) -> tuple[np.ndarray, np.ndarray]:
    """Specification-vs-diagram matrix → (scores, labels); every off-diagonal entry is a negative."""
    if ref_names is None:
        return matrix_to_pairs_full(np.asarray(matrix, dtype=float))
    labels = (np.asarray(ref_names)[:, None] == np.asarray(gen_names)[None, :]).astype(int).ravel()
    scores = np.asarray(matrix, dtype=float).ravel()
    valid = ~np.isnan(scores)
    return scores[valid], labels[valid]


def matrix_to_pairs_extrinsic(matrix, gen_names, ref_names=None) -> tuple[np.ndarray, np.ndarray]:
    """Cross-role matrix → (scores, labels): diagonal positives, upper-triangle negatives (square case)."""
    matrix = np.asarray(matrix, dtype=float)
    scores, labels = [], []
    n_refs, n_gens = matrix.shape

    if ref_names is None:
        for i in range(n_refs):
            v = matrix[i, i]
            if not np.isnan(v):
                scores.append(v)
                labels.append(1)
        for i in range(n_refs):
            for j in range(i + 1, n_gens):
                v = matrix[i, j]
                if not np.isnan(v):
                    scores.append(v)
                    labels.append(0)
    else:
        for i in range(n_refs):
            for j in range(n_gens):
                v = matrix[i, j]
                if np.isnan(v):
                    continue
                scores.append(v)
                labels.append(1 if ref_names[i] == gen_names[j] else 0)

    return np.array(scores, dtype=float), np.array(labels, dtype=int)


def _find_threshold_pr(y_true, y_score) -> float:
    """Threshold closest to (1, 1) on the precision-recall curve."""
    from sklearn.metrics import precision_recall_curve

    prec, rec, thr = precision_recall_curve(y_true, y_score)
    distances = np.sqrt((1 - prec[1:]) ** 2 + (1 - rec[1:]) ** 2)
    return float(thr[np.argmin(distances)])


def run_calibration(scores, labels, k=K_FOLDS, n_bootstrap=N_BOOTSTRAP, random_state=RANDOM_STATE, groups=None):
    """k-fold CV with bootstrap threshold search on each train fold (the notebook's ``run_calibration``).

    Returns:
        (median_threshold, fold_thresholds, oof_pred, oof_true, oof_groups or None)
    """
    from sklearn.model_selection import KFold

    scores = np.asarray(scores, dtype=float)
    labels = np.asarray(labels, dtype=int)
    rng = np.random.RandomState(random_state)
    kf = KFold(n_splits=k, shuffle=True, random_state=random_state)
    groups_arr = np.asarray(groups) if groups is not None else None

    fold_thresholds, y_pred_parts, y_true_parts, group_parts = [], [], [], []

    for train_idx, val_idx in kf.split(scores):
        tr_scores, tr_labels = scores[train_idx], labels[train_idx]

        bt = []
        for _ in range(n_bootstrap):
            idx = rng.choice(len(tr_scores), size=len(tr_scores), replace=True)
            bt.append(_find_threshold_pr(tr_labels[idx], tr_scores[idx]))

        fold_thr = float(np.median(bt))
        fold_thresholds.append(fold_thr)

        y_pred_parts.append((scores[val_idx] >= fold_thr).astype(int))
        y_true_parts.append(labels[val_idx])
        if groups_arr is not None:
            group_parts.append(groups_arr[val_idx])

    oof_groups = np.concatenate(group_parts) if group_parts else None

    return (
        float(np.median(fold_thresholds)),
        fold_thresholds,
        np.concatenate(y_pred_parts),
        np.concatenate(y_true_parts),
        oof_groups,
    )


def report_row(y_true, y_pred, **meta) -> dict[str, Any]:
    """Flat classification report (the notebook's ``report_row``: CSV columns of ``calibration_*.csv``)."""
    from sklearn.metrics import classification_report

    rpt = classification_report(y_true, y_pred, output_dict=True, zero_division=0)
    row = dict(meta)
    for key, val in rpt.items():
        if isinstance(val, dict):
            for metric, v in val.items():
                row[f"{key}__{metric}"] = v
        else:
            row[key] = val
    row["tpr"] = rpt.get("1", {}).get("recall", float("nan"))
    row["fpr"] = 1.0 - rpt.get("0", {}).get("recall", float("nan"))
    return row


@dataclass(frozen=True)
class CalibrationMatrix:
    """One calibration matrix as written by the presets (``MatrixResult`` + its role pair)."""

    dataset: str
    left_role: str
    right_role: str
    item_names: list[str]
    matrix: list[list[float | None]]
    ref_names: list[str] | None = None

    @property
    def is_intrinsic(self) -> bool:
        return self.left_role == "text"

    @property
    def is_same_role(self) -> bool:
        return self.left_role == self.right_role

    @property
    def has_shuffle(self) -> bool:
        return "shuffle" in self.left_role or "shuffle" in self.right_role

    def array(self) -> np.ndarray:
        return np.array([[np.nan if v is None else v for v in row] for row in self.matrix], dtype=float)


def pairs_for(matrices: Iterable[CalibrationMatrix], mode: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(scores, labels, dataset groups) of the matrices used by the notebook for a mode.

    ``intrinsic``: spec-vs-diagram matrices without shuffle on the diagram side. ``extrinsic``: cross-role
    diagram matrices without shuffle roles and without same-role matrices.
    """
    selected = []
    for m in matrices:
        if mode == "intrinsic":
            if m.is_intrinsic and "shuffle" not in m.right_role:
                selected.append((m, *matrix_to_pairs_intrinsic(m.array(), m.item_names, m.ref_names)))
        elif not m.is_intrinsic and not m.is_same_role and not m.has_shuffle:
            selected.append((m, *matrix_to_pairs_extrinsic(m.array(), m.item_names, m.ref_names)))
    if not selected:
        return np.array([]), np.array([], dtype=int), np.array([])
    scores = np.concatenate([s for _, s, _ in selected])
    labels = np.concatenate([l for _, _, l in selected])
    groups = np.concatenate([[m.dataset] * len(s) for m, s, _ in selected])
    return scores, labels, groups


def pairs_by_dataset(matrices: Iterable[CalibrationMatrix], mode: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Same pairs as `pairs_for`, concatenated dataset by dataset in sorted order (CodeBLEU / structural cells)."""
    scores, labels, groups = pairs_for(matrices, mode)
    order = []
    for ds in sorted(set(groups.tolist())):
        order.extend(np.flatnonzero(groups == ds).tolist())
    order = np.array(order, dtype=int)
    if not len(order):
        return scores, labels, groups
    return scores[order], labels[order], groups[order]


def calibrate(
    scores: np.ndarray,
    labels: np.ndarray,
    groups: np.ndarray,
    **meta: Any,
) -> tuple[float, list[dict[str, Any]]]:
    """Fits the threshold and returns it with the report rows (``all`` + one per dataset, OOF rates)."""
    threshold, _, oof_pred, oof_true, oof_groups = run_calibration(scores, labels, groups=groups)
    rows = [report_row(oof_true, oof_pred, **meta, dataset="all", threshold=threshold)]
    for ds in sorted(set(groups.tolist())):
        mask = oof_groups == ds
        rows.append(report_row(oof_true[mask], oof_pred[mask], **meta, dataset=ds, threshold=threshold))
    return threshold, rows


def judge_rows(records: list[dict[str, Any]], **meta: Any) -> list[dict[str, Any]]:
    """Report rows of an LLM judge (no threshold): ``records`` have ``dataset``, ``mode``, ``expected``, ``decision``.

    Unparseable decisions (None) count as rejections.
    """
    rows = []
    for mode in ("intrinsic", "extrinsic"):
        sub = [r for r in records if r["mode"] == mode]
        if not sub:
            continue
        y_true = np.array([int(bool(r["expected"])) for r in sub])
        y_pred = np.array([int(bool(r["decision"])) for r in sub])
        rows.append(report_row(y_true, y_pred, **meta, mode=mode, dataset="all", threshold=float("nan")))
        for ds in sorted({r["dataset"] for r in sub}):
            idx = [i for i, r in enumerate(sub) if r["dataset"] == ds]
            rows.append(report_row(y_true[idx], y_pred[idx], **meta, mode=mode, dataset=ds, threshold=float("nan")))
    return rows
