"""Validate answer citation references against retrieved evidence labels."""

from dataclasses import dataclass
import re
from uuid import UUID

from engineering_intelligence.qa.context import AnswerContext, ContextSource


_CITATION_PATTERN = re.compile(r"\[(S\d+)\]")


@dataclass(frozen=True)
class CitationReference:
    """A valid source reference mentioned by an answer."""

    source_id: str
    path: str
    line_start: int
    line_end: int
    repository_id: UUID
    revision_sha: str


@dataclass(frozen=True)
class CitationValidation:
    """Citation-ID validation result; semantic support is not evaluated."""

    references_valid: bool
    citations: tuple[CitationReference, ...]
    unknown_source_ids: tuple[str, ...]
    missing_citation: bool
    empty_answer: bool
    semantic_support_checked: bool = False


def validate_answer_citations(
    answer: str,
    context: AnswerContext,
) -> CitationValidation:
    """Ensure answer citation labels exist in its context.

    This checks only citation identifiers and required citation presence. It
    cannot establish whether the cited excerpt entails a natural-language claim.
    """
    if not isinstance(answer, str):
        raise TypeError("answer must be text")
    known: dict[str, ContextSource] = {source.source_id: source for source in context.sources}
    mentioned = _CITATION_PATTERN.findall(answer)
    unknown = tuple(sorted(set(mentioned) - known.keys()))
    valid_refs = tuple(
        CitationReference(
            source_id=source_id,
            path=known[source_id].path,
            line_start=known[source_id].line_start,
            line_end=known[source_id].line_end,
            repository_id=known[source_id].repository_id,
            revision_sha=known[source_id].revision_sha,
        )
        for source_id in dict.fromkeys(mentioned)
        if source_id in known
    )
    empty = not answer.strip()
    missing = bool(context.sources and not mentioned and not empty)
    return CitationValidation(
        references_valid=not empty and not unknown and not missing,
        citations=valid_refs,
        unknown_source_ids=unknown,
        missing_citation=missing,
        empty_answer=empty,
    )
