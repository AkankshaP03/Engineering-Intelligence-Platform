"""Small labeled metrics for ChangeGuard test-impact candidates."""

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class TestImpactMetrics:
    """Binary path-level precision and recall for candidate test files."""

    candidate_count: int
    relevant_count: int
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float
    recall: float
    f1: float


def evaluate_test_impact(
    candidate_paths: Iterable[str],
    relevant_paths: Iterable[str],
) -> TestImpactMetrics:
    """Compare candidate paths with a hand-labeled set of affected test files."""
    candidates = set(candidate_paths)
    relevant = set(relevant_paths)
    true_positives = len(candidates & relevant)
    false_positives = len(candidates - relevant)
    false_negatives = len(relevant - candidates)
    precision = true_positives / len(candidates) if candidates else 0.0
    recall = true_positives / len(relevant) if relevant else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return TestImpactMetrics(
        candidate_count=len(candidates),
        relevant_count=len(relevant),
        true_positives=true_positives,
        false_positives=false_positives,
        false_negatives=false_negatives,
        precision=precision,
        recall=recall,
        f1=f1,
    )
