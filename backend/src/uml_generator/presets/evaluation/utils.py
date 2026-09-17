from __future__ import annotations

"""Utility functions for calibration and evaluation of threshold-based classification."""

import functools
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

T = TypeVar("T")


@dataclass
class LabeledScore:
    """A similarity score paired with a correctness label.

    Attributes:
        score (float): The similarity score.
        is_correct (bool): Whether the item is actually correct.
    """

    score: float
    is_correct: bool


@dataclass
class CalibrationFoldResult:
    """Outcome for a single calibration fold.

    Attributes:
        threshold (float): The optimal threshold found for this fold.
        test_result (float): The performance metric on the test set.
    """

    threshold: float
    test_result: float


@dataclass
class KFoldCalibrationResult:
    """Aggregated results from k-fold cross-validation of a calibration function.

    Attributes:
        avg_threshold (float): Mean threshold across all k folds.
        avg_test_result (float): Mean test-set metric across all k folds.
        fold_results (list[CalibrationFoldResult] | None): Per-fold results if
            return_fold_data=True, otherwise None.
    """

    avg_threshold: float
    avg_test_result: float
    fold_results: list[CalibrationFoldResult] | None


def find_optimal_threshold(scored: list[LabeledScore]) -> float:
    """Return the decision threshold that maximises accuracy on *scored*.

    Candidates are the midpoints between every pair of adjacent distinct scores,
    so the result is exact (not a grid approximation).

    Args:
        scored (list[LabeledScore]): A list of scores and labels.

    Returns:
        float: The optimal threshold.

    Raises:
        ValueError: If the scored list is empty.
    """
    if not scored:
        raise ValueError("Cannot find threshold from an empty score list")

    unique = sorted({s.score for s in scored})
    if len(unique) == 1:
        return unique[0]

    candidates = [
        (unique[i] + unique[i + 1]) / 2 for i in range(len(unique) - 1)
    ]

    def accuracy_at(t: float) -> float:
        return sum((s.score >= t) == s.is_correct for s in scored) / len(scored)

    return max(candidates, key=accuracy_at)


def evaluate_threshold(threshold: float, scored: list[LabeledScore]) -> float:
    """Return the fraction of *scored* correctly classified by *threshold*.

    A score >= threshold is predicted as correct; below threshold as incorrect.

    Args:
        threshold (float): The decision threshold to evaluate.
        scored (list[LabeledScore]): A list of scores and labels.

    Returns:
        float: The accuracy (fraction of correctly classified items).
            Returns 0.0 for an empty list.
    """
    if not scored:
        return 0.0
    return sum((s.score >= threshold) == s.is_correct for s in scored) / len(scored)


def k_fold_cross_validation(
    k: int = 5,
) -> Callable[
    [Callable[[list[Any], list[Any]], CalibrationFoldResult]],
    Callable[..., KFoldCalibrationResult],
]:
    """Decorator factory that wraps a calibration function with k-fold cross-validation.

    The wrapped calibration function must have the signature:
        (train: list[T], test: list[T]) -> CalibrationFoldResult

    The decorated function has the signature:
        (data: Sequence[T], *, return_fold_data: bool = False) -> KFoldCalibrationResult

    Args:
        k (int): Number of folds. Defaults to 5.

    Returns:
        Callable: A decorator that transforms a calibration function into a
            k-fold cross-validation function.

    Raises:
        ValueError: If k < 2.
    """
    if k < 2:
        raise ValueError(f"k must be >= 2, got {k}")

    def decorator(
        fn: Callable[[list[Any], list[Any]], CalibrationFoldResult],
    ) -> Callable[..., KFoldCalibrationResult]:
        """Decorator that applies the k-fold cross-validation logic.

        Args:
            fn (Callable): The calibration function to wrap.

        Returns:
            Callable: The wrapped function.
        """

        @functools.wraps(fn)
        def wrapper(
            data: Sequence[Any],
            *,
            return_fold_data: bool = False,
        ) -> KFoldCalibrationResult:
            """The wrapped function that executes the k-fold cross-validation.

            Args:
                data (Sequence[Any]): The dataset to perform CV on.
                return_fold_data (bool): Whether to include detailed results
                    for each fold.

            Returns:
                KFoldCalibrationResult: The aggregated results of the CV.

            Raises:
                ValueError: If the length of data is less than k.
            """
            items = list(data)
            n = len(items)

            if n < k:
                raise ValueError(
                    f"Cannot run {k}-fold CV: only {n} items available, need at least k={k}"
                )

            fold_size = n // k
            fold_results: list[CalibrationFoldResult] = []

            for fold_index in range(k):
                start = fold_index * fold_size
                # Last fold absorbs any remainder so no items are dropped.
                end = start + fold_size if fold_index < k - 1 else n

                test_data = items[start:end]
                train_data = items[:start] + items[end:]

                fold_results.append(fn(train_data, test_data))

            avg_threshold = sum(r.threshold for r in fold_results) / k
            avg_test_result = sum(r.test_result for r in fold_results) / k

            return KFoldCalibrationResult(
                avg_threshold=avg_threshold,
                avg_test_result=avg_test_result,
                fold_results=fold_results if return_fold_data else None,
            )

        return wrapper

    return decorator
