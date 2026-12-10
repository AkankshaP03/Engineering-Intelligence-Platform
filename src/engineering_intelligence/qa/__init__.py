"""Source-grounded question answering contracts and evidence assembly."""

from engineering_intelligence.qa.citations import (
    CitationReference,
    CitationValidation,
    validate_answer_citations,
)
from engineering_intelligence.qa.context import (
    AnswerContext,
    ContextSource,
    QuestionContextError,
    build_answer_context,
)
from engineering_intelligence.qa.service import (
    AnswerProvider,
    AnswerResult,
    answer_question,
)

__all__ = [
    "AnswerContext",
    "AnswerProvider",
    "AnswerResult",
    "CitationReference",
    "CitationValidation",
    "ContextSource",
    "QuestionContextError",
    "answer_question",
    "build_answer_context",
    "validate_answer_citations",
]
