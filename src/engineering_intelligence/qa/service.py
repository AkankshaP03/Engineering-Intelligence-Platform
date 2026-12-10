"""Provider boundary for source-grounded RepoGraph answers."""

from dataclasses import dataclass
from typing import Protocol

from engineering_intelligence.qa.citations import (
    CitationValidation,
    validate_answer_citations,
)
from engineering_intelligence.qa.context import AnswerContext, build_answer_context
from engineering_intelligence.retrieval.lexical import BM25Index


class AnswerProvider(Protocol):
    """Contract for a future explicitly selected local or hosted model adapter."""

    def generate(self, context: AnswerContext) -> str:
        """Generate a draft answer from the supplied question and evidence."""


@dataclass(frozen=True)
class AnswerResult:
    """Draft answer with its exact retrieval context and citation check."""

    answer: str
    context: AnswerContext
    citation_validation: CitationValidation


def answer_question(
    question: str,
    index: BM25Index,
    provider: AnswerProvider,
    *,
    top_k: int = 5,
    max_context_chars: int = 12_000,
) -> AnswerResult:
    """Assemble evidence, call the supplied adapter, and validate its citations.

    No provider implementation is configured by this package. Callers must
    explicitly pass an adapter; this function never selects a remote service.
    """
    context = build_answer_context(
        question,
        index,
        top_k=top_k,
        max_context_chars=max_context_chars,
    )
    answer = provider.generate(context)
    validation = validate_answer_citations(answer, context)
    return AnswerResult(answer, context, validation)
