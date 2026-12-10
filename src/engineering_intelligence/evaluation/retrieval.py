"""Ranking metrics for small, labeled retrieval datasets."""

from dataclasses import dataclass
import math
from time import perf_counter

from engineering_intelligence.retrieval.lexical import BM25Index


@dataclass(frozen=True)
class RetrievalCase:
    """A query and the source paths labeled as relevant."""

    query: str
    relevant_paths: tuple[str, ...]


@dataclass(frozen=True)
class RetrievalMetrics:
    """Macro-averaged ranking scores and observed query latency."""

    query_count: int
    k: int
    precision_at_k: float
    recall_at_k: float
    hit_at_k: float
    mrr_at_k: float
    ndcg_at_k: float
    mean_latency_ms: float


def _unique_paths(paths: list[str]) -> list[str]:
    return list(dict.fromkeys(paths))


def evaluate_retrieval(
    index: BM25Index,
    cases: tuple[RetrievalCase, ...],
    *,
    k: int = 5,
) -> RetrievalMetrics:
    """Compute macro-averaged binary relevance metrics at ``k``.

    Duplicate chunks from one file count once, using their highest-ranked
    position. Latency is measured for transparency and is not asserted by tests.
    """
    if not cases:
        raise ValueError("evaluation dataset must contain at least one query")
    if not isinstance(k, int) or isinstance(k, bool) or k <= 0:
        raise ValueError("k must be a positive integer")

    precisions: list[float] = []
    recalls: list[float] = []
    hits: list[float] = []
    reciprocal_ranks: list[float] = []
    ndcgs: list[float] = []
    latency_total = 0.0
    for case in cases:
        relevant = set(case.relevant_paths)
        if not case.query.strip() or not relevant:
            raise ValueError("each query needs text and at least one relevant path")
        started = perf_counter()
        ranked = _unique_paths(
            [
                hit.document.path
                for hit in index.search(case.query, k=max(1, len(index.documents)))
            ]
        )[:k]
        latency_total += (perf_counter() - started) * 1000
        relevant_count = sum(path in relevant for path in ranked)
        precisions.append(relevant_count / k)
        recalls.append(relevant_count / len(relevant))
        hits.append(float(relevant_count > 0))
        first_rank = next(
            (rank for rank, path in enumerate(ranked, start=1) if path in relevant),
            None,
        )
        reciprocal_ranks.append(1.0 / first_rank if first_rank else 0.0)
        dcg = sum(
            1.0 / math.log2(rank + 1)
            for rank, path in enumerate(ranked, start=1)
            if path in relevant
        )
        ideal_count = min(len(relevant), k)
        ideal_dcg = sum(
            1.0 / math.log2(rank + 1)
            for rank in range(1, ideal_count + 1)
        )
        ndcgs.append(dcg / ideal_dcg if ideal_dcg else 0.0)

    count = len(cases)
    return RetrievalMetrics(
        query_count=count,
        k=k,
        precision_at_k=sum(precisions) / count,
        recall_at_k=sum(recalls) / count,
        hit_at_k=sum(hits) / count,
        mrr_at_k=sum(reciprocal_ranks) / count,
        ndcg_at_k=sum(ndcgs) / count,
        mean_latency_ms=latency_total / count,
    )
