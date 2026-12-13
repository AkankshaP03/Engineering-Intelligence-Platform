"""Small labeled metrics for ChangeGuard test-impact candidates."""

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class CandidateMetrics:
    """Binary precision and recall for one set of labeled candidate IDs."""

    candidate_count: int
    relevant_count: int
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float
    recall: float
    f1: float


def evaluate_candidates(
    candidate_paths: Iterable[str],
    relevant_paths: Iterable[str],
) -> CandidateMetrics:
    """Compare candidate IDs with an independently labeled relevant set."""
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
    return CandidateMetrics(
        candidate_count=len(candidates),
        relevant_count=len(relevant),
        true_positives=true_positives,
        false_positives=false_positives,
        false_negatives=false_negatives,
        precision=precision,
        recall=recall,
        f1=f1,
    )


# Keep the original test-impact name for callers and fixtures already using it.
TestImpactMetrics = CandidateMetrics


def evaluate_test_impact(
    candidate_paths: Iterable[str],
    relevant_paths: Iterable[str],
) -> CandidateMetrics:
    """Backward-compatible name for the test-path evaluation helper."""
    return evaluate_candidates(candidate_paths, relevant_paths)
