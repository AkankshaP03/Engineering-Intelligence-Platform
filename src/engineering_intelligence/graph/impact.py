"""Compare two revision graphs and report static import impact evidence."""

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from engineering_intelligence.graph.imports import CodeGraph, ImportEdge
from engineering_intelligence.parsing.python_ast import ParsedSymbol


ChangeKind = Literal["added", "removed", "modified"]
RevisionSide = Literal["base", "head"]


class ImpactAnalysisError(ValueError):
    """The graphs cannot be compared as revisions of one repository."""


@dataclass(frozen=True)
class ModuleChange:
    """A changed source file, identified by content digest."""

    path: str
    change: ChangeKind
    base_sha256: str | None
    head_sha256: str | None


@dataclass(frozen=True)
class SymbolChange:
    """A symbol addition, removal, or AST change with source locations."""

    path: str
    module_name: str
    qualified_name: str
    kind: Literal["class", "function"]
    change: ChangeKind
    base_lines: tuple[int, int] | None
    head_lines: tuple[int, int] | None
    base_ast_sha256: str | None
    head_ast_sha256: str | None


@dataclass(frozen=True)
class ImportImpact:
    """An import statement pointing to a changed module in one revision."""

    revision_side: RevisionSide
    importer_path: str
    importer_line: int
    changed_module_path: str
    requested_module: str


@dataclass(frozen=True)
class TestImpactCandidate:
    """A test module with a resolved static import of a changed module."""

    test_path: str
    changed_module_path: str
    base_import_lines: tuple[int, ...]
    head_import_lines: tuple[int, ...]


@dataclass(frozen=True)
class ChangeImpactReport:
    """Deterministic, static impact evidence between two repository revisions."""

    repository_id: UUID
    base_commit_sha: str
    head_commit_sha: str
    changed_modules: tuple[ModuleChange, ...]
    changed_symbols: tuple[SymbolChange, ...]
    import_impacts: tuple[ImportImpact, ...]
    test_candidates: tuple[TestImpactCandidate, ...]


def _symbol_map(graph: CodeGraph) -> dict[tuple[str, str, str], tuple[str, ParsedSymbol]]:
    return {
        (module.path, symbol.qualified_name, symbol.kind): (module.module_name, symbol)
        for module in graph.modules
        for symbol in module.symbols
    }


def _module_changes(base: CodeGraph, head: CodeGraph) -> tuple[ModuleChange, ...]:
    base_by_path = {module.path: module for module in base.modules}
    head_by_path = {module.path: module for module in head.modules}
    changes: list[ModuleChange] = []
    for path in sorted(base_by_path.keys() | head_by_path.keys()):
        previous = base_by_path.get(path)
        current = head_by_path.get(path)
        if previous is None:
            change: ChangeKind = "added"
        elif current is None:
            change = "removed"
        elif previous.source_sha256 != current.source_sha256:
            change = "modified"
        else:
            continue
        changes.append(
            ModuleChange(
                path=path,
                change=change,
                base_sha256=previous.source_sha256 if previous else None,
                head_sha256=current.source_sha256 if current else None,
            )
        )
    return tuple(changes)


def _symbol_changes(base: CodeGraph, head: CodeGraph) -> tuple[SymbolChange, ...]:
    before = _symbol_map(base)
    after = _symbol_map(head)
    changes: list[SymbolChange] = []
    for path, qualified_name, kind in sorted(before.keys() | after.keys()):
        previous_item = before.get((path, qualified_name, kind))
        current_item = after.get((path, qualified_name, kind))
        previous = previous_item[1] if previous_item else None
        current = current_item[1] if current_item else None
        if previous is None:
            change: ChangeKind = "added"
        elif current is None:
            change = "removed"
        elif previous.ast_sha256 != current.ast_sha256:
            change = "modified"
        else:
            continue
        module_name = (current_item or previous_item)[0]  # type: ignore[index]
        changes.append(
            SymbolChange(
                path=path,
                module_name=module_name,
                qualified_name=qualified_name,
                kind=kind,  # type: ignore[arg-type]
                change=change,
                base_lines=(previous.start_line, previous.end_line) if previous else None,
                head_lines=(current.start_line, current.end_line) if current else None,
                base_ast_sha256=previous.ast_sha256 if previous else None,
                head_ast_sha256=current.ast_sha256 if current else None,
            )
        )
    return tuple(changes)


def _impacts_for_side(
    graph: CodeGraph,
    side: RevisionSide,
    changed_paths: set[str],
) -> list[ImportImpact]:
    impacts: list[ImportImpact] = []
    for edge in graph.import_edges:
        if edge.resolution_status == "resolved" and edge.target_path in changed_paths:
            impacts.append(
                ImportImpact(
                    revision_side=side,
                    importer_path=edge.source_path,
                    importer_line=edge.source_line,
                    changed_module_path=edge.target_path,
                    requested_module=edge.requested_module,
                )
            )
    return impacts


def _is_test_module(path: str) -> bool:
    source_path = PurePosixPath(path)
    if source_path.suffix.lower() != ".py":
        return False
    return (
        any(part.lower() in {"test", "tests"} for part in source_path.parts[:-1])
        or source_path.name.startswith("test_")
        or source_path.name.endswith("_test.py")
    )


def _test_candidates(impacts: list[ImportImpact]) -> tuple[TestImpactCandidate, ...]:
    grouped: dict[tuple[str, str], dict[RevisionSide, set[int]]] = {}
    for impact in impacts:
        if not _is_test_module(impact.importer_path):
            continue
        key = (impact.importer_path, impact.changed_module_path)
        grouped.setdefault(key, {"base": set(), "head": set()})[
            impact.revision_side
        ].add(impact.importer_line)

    return tuple(
        TestImpactCandidate(
            test_path=test_path,
            changed_module_path=changed_path,
            base_import_lines=tuple(sorted(sides["base"])),
            head_import_lines=tuple(sorted(sides["head"])),
        )
        for (test_path, changed_path), sides in sorted(grouped.items())
    )


def compare_graphs(base: CodeGraph, head: CodeGraph) -> ChangeImpactReport:
    """Compare two commit graphs and find imports into changed files.

    The same module path and symbol qualified name define a symbol identity.
    Symbol fingerprints use attribute-free Python ASTs, so formatting-only
    changes do not count as symbol modifications. Module byte digests still
    report any source-file change. Import impacts are static declarations, not
    proof of runtime calls or usage.
    """
    if base.repository_id != head.repository_id:
        raise ImpactAnalysisError("graphs belong to different repositories")
    if not base.commit_sha or not head.commit_sha:
        raise ImpactAnalysisError("both graphs must be bound to commits")

    modules = _module_changes(base, head)
    changed_paths = {module.path for module in modules}
    impacts = _impacts_for_side(base, "base", changed_paths)
    impacts.extend(_impacts_for_side(head, "head", changed_paths))
    impacts.sort(
        key=lambda impact: (
            impact.changed_module_path,
            impact.importer_path,
            impact.importer_line,
            impact.revision_side,
        )
    )
    return ChangeImpactReport(
        repository_id=base.repository_id,
        base_commit_sha=base.commit_sha,
        head_commit_sha=head.commit_sha,
        changed_modules=modules,
        changed_symbols=_symbol_changes(base, head),
        import_impacts=tuple(impacts),
        test_candidates=_test_candidates(impacts),
    )
