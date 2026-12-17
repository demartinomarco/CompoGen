"""M3: calibration registry, π, the ported calibration fit and the recalibration plumbing."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from m3_support import FakeEmbedder, FakeJudge
from uml_generator.domains.contracts.common import CalibrationBackend, CalibrationStatus
from uml_generator.domains.contracts.evaluation import (
    CALIBRATIONS,
    MetricId,
    calibration_status,
    find_calibration,
    load_calibration_sets,
    rogan_gladen,
)
from uml_generator.evaluation_api import calibration_fit as fit
from uml_generator.evaluation_api.calibration_io import load_latest_evaluations, matrices_from_evaluations

ST, GGUF = CalibrationBackend.ST_HF, CalibrationBackend.LLAMACPP_GGUF
ICSA_EVALUATION = Path(__file__).resolve().parents[1] / "results" / "evaluation"
MAIN_CHECKOUT_EVALUATION = Path("/home/vincenzoscotti/PycharmProjects/CompoGen/backend/results/evaluation")


def test_icsa_calibrations_match_the_paper_csv() -> None:
    _, entry = find_calibration(MetricId.EMBEDDING_SPEC, model="Qwen/Qwen3-Embedding-4B", backend=ST)
    assert (entry.threshold, entry.tpr, entry.fpr) == (0.453125, 0.8421052631578947, 0.012519561815336422)
    assert entry.selected is True
    _, entry = find_calibration(MetricId.GRAPH_SIMILARITY, model="Qwen/Qwen3-Embedding-4B", backend=ST)
    assert entry.threshold == pytest.approx(0.48275862175275824) and entry.selected is False
    _, entry = find_calibration(MetricId.LLM_JUDGE_REFERENCE, model="Qwen3-8B-Q4_K_M", backend=None)
    assert entry.threshold is None and entry.tpr == pytest.approx(0.8653846153846154) and entry.model_host == "llamacpp"
    _, entry = find_calibration(MetricId.CODEBLEU)
    assert entry.threshold == pytest.approx(0.5172730201282167)
    _, lissa = find_calibration(MetricId.EMBEDDING_SPEC, model="Qwen/Qwen3-Embedding-4B", backend=ST, dataset="lissa")
    assert lissa.tpr == 0.8


def test_backend_must_match_for_embedding_metrics() -> None:
    assert find_calibration(MetricId.EMBEDDING_SPEC, model="Qwen/Qwen3-Embedding-4B", backend=GGUF) is None
    assert calibration_status(MetricId.EMBEDDING_SPEC, embedding_model="Qwen/Qwen3-Embedding-4B") == CalibrationStatus.PROVISIONAL
    assert calibration_status(MetricId.EMBEDDING_SPEC, embedding_model="Qwen/Qwen3-Embedding-4B",
                              embedding_backend=ST) == CalibrationStatus.CALIBRATED
    assert calibration_status(MetricId.SYNTAX) == CalibrationStatus.NOT_APPLICABLE
    assert calibration_status(MetricId.CODEBLEU) == CalibrationStatus.CALIBRATED


def test_new_backend_calibrations_are_shipped() -> None:
    ids = {c.id for c in CALIBRATIONS}
    assert "llamacpp-gguf-embedding-embeddinggemma-2" in ids
    for metric in (MetricId.EMBEDDING_SPEC, MetricId.EMBEDDING_REFERENCE):
        assert calibration_status(metric, embedding_model="embeddinggemma-2") == CalibrationStatus.CALIBRATED


def test_rogan_gladen() -> None:
    assert rogan_gladen(0.5, 0.9, 0.1) == pytest.approx(0.5)
    assert rogan_gladen(1.0, 0.8, 0.05) == 1.0 and rogan_gladen(0.0, 0.8, 0.05) == 0.0
    assert rogan_gladen(0.3, 0.5, 0.5) is None


def test_load_calibration_sets_from_a_directory(tmp_path: Path) -> None:
    (tmp_path / "calibration_x.json").write_text(json.dumps({
        "id": "x", "description": "d", "backend": "llamacpp-gguf", "version": "v",
        "entries": [{"metric": "embedding_spec", "mode": "intrinsic", "model": "m", "backend": "llamacpp-gguf",
                     "threshold": 0.5, "tpr": 0.9, "fpr": 0.1}],
    }))
    (sets,) = load_calibration_sets(tmp_path)
    assert sets.metrics == [MetricId.EMBEDDING_SPEC] and sets.models == ["m"]
    assert find_calibration(MetricId.EMBEDDING_SPEC, model="m", backend=GGUF, calibrations=(sets,))[1].threshold == 0.5


def test_pair_building() -> None:
    m = np.array([[0.9, 0.2], [0.3, 0.8]])
    s, l = fit.matrix_to_pairs_extrinsic(m, ["a", "b"])
    assert s.tolist() == [0.9, 0.8, 0.2] and l.tolist() == [1, 1, 0]
    s, l = fit.matrix_to_pairs_intrinsic(m, ["a", "b"])
    assert l.tolist() == [1, 0, 0, 1]
    s, l = fit.matrix_to_pairs_intrinsic(m, ["a", "b"], ["b", "a"])
    assert l.tolist() == [0, 1, 1, 0]


def test_fit_separates_a_clean_signal() -> None:
    rng = np.random.default_rng(0)
    scores = np.concatenate([rng.uniform(0.6, 1.0, 40), rng.uniform(0.0, 0.4, 160)])
    labels = np.array([1] * 40 + [0] * 160)
    threshold, rows = fit.calibrate(scores, labels, np.array(["d"] * 200), metric="embedding", model="m", mode="intrinsic")
    assert 0.3 <= threshold <= 0.65 and rows[0]["tpr"] == 1.0 and rows[0]["fpr"] < 0.02


def _icsa_archives() -> Path:
    for path in (ICSA_EVALUATION, MAIN_CHECKOUT_EVALUATION):
        if (path / "evaluation_embedding_calibration.tar").exists():
            return path
    pytest.skip("results/evaluation archives not extracted (tar xzf results.tar.gz)")


def test_fit_reproduces_the_icsa_thresholds_from_the_stored_matrices() -> None:
    root = _icsa_archives()
    emb = load_latest_evaluations(root / "evaluation_embedding_calibration.tar")
    expected = {
        ("Qwen/Qwen3-Embedding-4B", "intrinsic"): (0.453125, 0.8421052631578947, 0.012519561815336422),
        ("Qwen/Qwen3-Embedding-4B", "extrinsic"): (0.640625, 0.759493670886076, 0.04670912951167727),
        ("Qwen/Qwen3-Embedding-8B", "intrinsic"): (0.458984375, 0.7894736842105263, 0.020344287949921713),
    }
    for (model, mode), (thr, tpr, fpr) in expected.items():
        matrices = matrices_from_evaluations([d for d in emb.values() if d["eval_config"]["embedding_model"] == model])
        threshold, rows = fit.calibrate(*fit.pairs_for(matrices, mode), metric="embedding", model=model, mode=mode)
        assert (threshold, rows[0]["tpr"], rows[0]["fpr"]) == pytest.approx((thr, tpr, fpr), abs=1e-12)
    graph = load_latest_evaluations(root / "evaluation_graph_similarity_calibration.tar")
    matrices = matrices_from_evaluations(graph.values(), model_suffix="Qwen/Qwen3-Embedding-4B")
    threshold, rows = fit.calibrate(*fit.pairs_by_dataset(matrices, "extrinsic"), metric="structural", model="N/A", mode="extrinsic")
    assert threshold == pytest.approx(0.48275862175275824, abs=1e-12) and rows[0]["tpr"] == pytest.approx(0.5316455696202531)


def test_recalibration_reuses_the_icsa_calibration_sets(tmp_path: Path) -> None:
    from uml_generator.evaluation_api import recalibration as rc

    rows = rc.calibrate_embedding("fake-embed", embedder=FakeEmbedder(), work_dir=tmp_path / "work", out_dir=tmp_path)
    by_mode = {r["mode"]: r for r in rows if r["dataset"] == "all"}
    # Same calibration pairs as ICSA (calibration_embedding.csv supports): the
    # structure — modes and pair shapes — is what stays fixed; the counts
    # follow the dataset's diagram set (the variant diagrams of 116fc59 grew
    # it), so the pinned supports move with it.
    assert (by_mode["intrinsic"]["1__support"], by_mode["intrinsic"]["0__support"]) == (61, 651)
    assert (by_mode["extrinsic"]["1__support"], by_mode["extrinsic"]["0__support"]) == (84, 480)
    (written,) = load_calibration_sets(tmp_path)
    assert written.backend == GGUF and set(written.metrics) == {MetricId.EMBEDDING_SPEC, MetricId.EMBEDDING_REFERENCE}

    cells = rc.structural_cells()
    assert len(cells) == 558  # supports across all datasets; grows with the diagram set

    cases = rc.judge_cases()
    assert sum(c["mode"] == "intrinsic" and c["dataset"] == "se2_exams" for c in cases) == 1352
    judge_rows = rc.calibrate_judge("fake-judge", judge=FakeJudge(), work_dir=tmp_path / "work", out_dir=tmp_path, limit=40)
    assert judge_rows and not list(tmp_path.glob("calibration_llamacpp-gguf-judge-*"))  # subsets write no calibration
