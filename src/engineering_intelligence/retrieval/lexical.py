"""A small, deterministic BM25 index for local repository snapshots."""

from collections import Counter
from dataclasses import dataclass, field
from io import BytesIO
import math
from pathlib import PurePosixPath
import re
import tokenize as python_tokenize
from uuid import UUID

from engineering_intelligence.ingestion.snapshot import RepositorySnapshot


_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z_0-9]*|\d+")
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


class RetrievalIndexError(ValueError):
    """Snapshot identity, chunking, or query input is invalid."""


@dataclass(frozen=True)
class RetrievalDocument:
    """One source chunk, with exact file and line provenance."""

    document_id: str
    repository_id: UUID
    revision_sha: str
    path: str
    line_start: int
    line_end: int
    text: str = field(repr=False)


@dataclass(frozen=True)
class SearchHit:
    """One ranked document and its BM25 score."""

    document: RetrievalDocument
    score: float


@dataclass(frozen=True)
class IndexingDiagnostic:
    """A source file skipped because text could not be decoded safely."""

    path: str
    reason: str


def tokenize(text: str) -> tuple[str, ...]:
    """Tokenize words and code identifiers, retaining full and split forms."""
    terms: list[str] = []
    for match in _IDENTIFIER.finditer(text):
        value = match.group(0)
        terms.append(value.casefold())
        components = _CAMEL_BOUNDARY.sub(" ", value).replace("_", " ").split()
        terms.extend(component.casefold() for component in components if component)
    return tuple(terms)


def _decode(path: str, content: bytes) -> str:
    if PurePosixPath(path).suffix.lower() in {".py", ".pyi"}:
        encoding, _ = python_tokenize.detect_encoding(BytesIO(content).readline)
        return content.decode(encoding)
    return content.decode("utf-8")


class BM25Index:
    """Immutable-in-practice BM25 statistics and revision-scoped documents."""

    def __init__(
        self,
        repository_id: UUID,
        revision_sha: str,
        snapshot_sha256: str,
        documents: tuple[RetrievalDocument, ...],
        document_terms: tuple[tuple[str, ...], ...],
        diagnostics: tuple[IndexingDiagnostic, ...],
    ) -> None:
        self.repository_id = repository_id
        self.revision_sha = revision_sha
        self.snapshot_sha256 = snapshot_sha256
        self.documents = documents
        self.diagnostics = diagnostics
        self._document_terms = document_terms
        self._average_length = (
            sum(map(len, document_terms)) / len(document_terms) if document_terms else 0.0
        )
        frequencies: Counter[str] = Counter()
        for terms in document_terms:
            frequencies.update(set(terms))
        self._document_frequencies = frequencies

    def search(self, query: str, *, k: int = 5) -> tuple[SearchHit, ...]:
        """Return up to ``k`` positive-scoring results in stable rank order."""
        if not isinstance(k, int) or isinstance(k, bool) or k <= 0:
            raise RetrievalIndexError("k must be a positive integer")
        query_terms = Counter(tokenize(query))
        if not query_terms or not self.documents:
            return ()

        count = len(self.documents)
        average_length = self._average_length or 1.0
        scored: list[SearchHit] = []
        for document, terms in zip(self.documents, self._document_terms, strict=True):
            term_counts = Counter(terms)
            length = len(terms)
            score = 0.0
            for term, query_frequency in query_terms.items():
                frequency = term_counts.get(term, 0)
                if frequency == 0:
                    continue
                document_frequency = self._document_frequencies[term]
                inverse_frequency = math.log(
                    1.0 + (count - document_frequency + 0.5) / (document_frequency + 0.5)
                )
                numerator = frequency * (1.5 + 1.0)
                denominator = frequency + 1.5 * (
                    1.0 - 0.75 + 0.75 * length / average_length
                )
                score += query_frequency * inverse_frequency * numerator / denominator
            if score > 0.0:
                scored.append(SearchHit(document=document, score=score))

        scored.sort(
            key=lambda hit: (
                -hit.score,
                hit.document.path,
                hit.document.line_start,
                hit.document.document_id,
            )
        )
        return tuple(scored[:k])


def build_bm25_index(
    snapshot: RepositorySnapshot,
    *,
    chunk_lines: int = 80,
    overlap_lines: int = 15,
) -> BM25Index:
    """Build an in-memory BM25 index from a Git-bound snapshot.

    Text is chunked into overlapping line ranges. No files or model providers
    are contacted, and source contents remain in process memory.
    """
    repository_id = snapshot.repository_id
    revision_sha = snapshot.revision_sha
    if repository_id is None or not revision_sha:
        raise RetrievalIndexError("snapshot must be bound to a repository and commit")
    if (
        not isinstance(chunk_lines, int)
        or isinstance(chunk_lines, bool)
        or chunk_lines <= 0
        or not isinstance(overlap_lines, int)
        or isinstance(overlap_lines, bool)
        or overlap_lines < 0
        or overlap_lines >= chunk_lines
    ):
        raise RetrievalIndexError("chunk size must be positive and overlap smaller than it")

    documents: list[RetrievalDocument] = []
    term_lists: list[tuple[str, ...]] = []
    diagnostics: list[IndexingDiagnostic] = []
    step = chunk_lines - overlap_lines
    for file in snapshot.files:
        try:
            source = _decode(file.path, file.content)
        except (LookupError, SyntaxError, UnicodeDecodeError):
            diagnostics.append(IndexingDiagnostic(file.path, "text decoding failed"))
            continue
        lines = source.splitlines()
        if not lines:
            continue
        for offset in range(0, len(lines), step):
            chunk = lines[offset : offset + chunk_lines]
            if not chunk:
                break
            start_line = offset + 1
            end_line = offset + len(chunk)
            text = "\n".join(chunk)
            terms = tokenize(text)
            if terms:
                documents.append(
                    RetrievalDocument(
                        document_id=f"{file.path}:{start_line}-{end_line}",
                        repository_id=repository_id,
                        revision_sha=revision_sha,
                        path=file.path,
                        line_start=start_line,
                        line_end=end_line,
                        text=text,
                    )
                )
                term_lists.append(terms)
            if offset + chunk_lines >= len(lines):
                break

    return BM25Index(
        repository_id,
        revision_sha,
        snapshot.sha256,
        tuple(documents),
        tuple(term_lists),
        tuple(diagnostics),
    )
