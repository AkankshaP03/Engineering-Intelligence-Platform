"""In-memory retrieval services over revision-bound repository evidence."""

from engineering_intelligence.retrieval.lexical import (
    BM25Index,
    IndexingDiagnostic,
    RetrievalIndexError,
    RetrievalDocument,
    SearchHit,
    build_bm25_index,
    tokenize,
)

__all__ = [
    "BM25Index",
    "IndexingDiagnostic",
    "RetrievalIndexError",
    "RetrievalDocument",
    "SearchHit",
    "build_bm25_index",
    "tokenize",
]
