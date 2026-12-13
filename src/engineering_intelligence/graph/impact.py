"""Compare two revision graphs and report static import impact evidence."""

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from engineering_intelligence.graph.imports import CodeGraph, FileNode, ImportEdge
from engineering_intelligence.parsing.python_ast import ParsedSymbol


ChangeKind = Literal["added", "removed", "modified"]
FileChangeKind = Literal["added", "removed", "modified", "renamed"]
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
class FileChange:
    """A path-level change between two revision file manifests."""

    base_path: str | None
    head_path: str | None
    change: FileChangeKind
    base_sha256: str | None
    head_sha256: str | None
    base_size_bytes: int | None
    head_size_bytes: int | None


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
class SymbolTestImpactCandidate:
    """A test import that names a changed top-level class or function."""

    test_path: str
    changed_module_path: str
    changed_symbol: str
    base_import_lines: tuple[int, ...]
    head_import_lines: tuple[int, ...]


@dataclass(frozen=True)
class TestCallImpactCandidate:
    """A test function that calls an imported, changed top-level symbol."""

    test_path: str
    changed_module_path: str
    changed_symbol: str
    base_import_lines: tuple[int, ...]
    head_import_lines: tuple[int, ...]
    base_call_lines: tuple[int, ...]
    head_call_lines: tuple[int, ...]


@dataclass(frozen=True)
class OneHopTestCallPathCandidate:
    """A test call that reaches a changed function through one imported function."""

    test_path: str
    intermediate_module_path: str
    intermediate_symbol: str
    changed_module_path: str
    changed_symbol: str
    base_test_import_lines: tuple[int, ...]
    head_test_import_lines: tuple[int, ...]
    base_test_call_lines: tuple[int, ...]
    head_test_call_lines: tuple[int, ...]
    base_intermediate_import_lines: tuple[int, ...]
    head_intermediate_import_lines: tuple[int, ...]
    base_intermediate_call_lines: tuple[int, ...]
    head_intermediate_call_lines: tuple[int, ...]


@dataclass(frozen=True)
class TwoHopTestCallPathCandidate:
    """A test call that reaches a changed function through two imported functions."""

    test_path: str
    first_intermediate_module_path: str
    first_intermediate_symbol: str
    second_intermediate_module_path: str
    second_intermediate_symbol: str
    changed_module_path: str
    changed_symbol: str
    base_test_import_lines: tuple[int, ...]
    head_test_import_lines: tuple[int, ...]
    base_test_call_lines: tuple[int, ...]
    head_test_call_lines: tuple[int, ...]
    base_first_intermediate_import_lines: tuple[int, ...]
    head_first_intermediate_import_lines: tuple[int, ...]
    base_first_intermediate_call_lines: tuple[int, ...]
    head_first_intermediate_call_lines: tuple[int, ...]
    base_second_intermediate_import_lines: tuple[int, ...]
    head_second_intermediate_import_lines: tuple[int, ...]
    base_second_intermediate_call_lines: tuple[int, ...]
    head_second_intermediate_call_lines: tuple[int, ...]


@dataclass(frozen=True)
class ApiImpactCandidate:
    """A changed function mapped to a literal HTTP route decorator."""

    method: str
    route_path: str
    handler_path: str
    handler_symbol: str
    base_route_lines: tuple[int, ...]
    head_route_lines: tuple[int, ...]
    base_handler_lines: tuple[int, ...]
    head_handler_lines: tuple[int, ...]


@dataclass(frozen=True)
class DocumentationImpactCandidate:
    """A documentation code-span reference to a changed symbol."""

    documentation_path: str
    changed_module_path: str
    changed_symbol: str
    base_reference_lines: tuple[int, ...]
    head_reference_lines: tuple[int, ...]


@dataclass(frozen=True)
class ChangeImpactReport:
    """Deterministic, static impact evidence between two repository revisions."""

    repository_id: UUID
    base_commit_sha: str
    head_commit_sha: str
    changed_files: tuple[FileChange, ...]
    changed_modules: tuple[ModuleChange, ...]
    changed_symbols: tuple[SymbolChange, ...]
    import_impacts: tuple[ImportImpact, ...]
    test_candidates: tuple[TestImpactCandidate, ...]
    symbol_test_candidates: tuple[SymbolTestImpactCandidate, ...]
    test_call_candidates: tuple[TestCallImpactCandidate, ...]
    test_call_path_candidates: tuple[OneHopTestCallPathCandidate, ...]
    test_call_two_hop_candidates: tuple[TwoHopTestCallPathCandidate, ...]
    api_candidates: tuple[ApiImpactCandidate, ...]
    documentation_candidates: tuple[DocumentationImpactCandidate, ...]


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


def _file_changes(base: CodeGraph, head: CodeGraph) -> tuple[FileChange, ...]:
    """Compare complete snapshot manifests, pairing only unambiguous exact renames."""
    if base.file_manifest_complete and head.file_manifest_complete:
        base_by_path = {item.path: item for item in base.files}
        head_by_path = {item.path: item for item in head.files}
    else:
        # A missing manifest means the historical path set is unknown. Compare
        # only Python modules stored in both graph artifacts to avoid labeling
        # every newly visible non-Python path as an addition.
        base_by_path = {
            item.path: FileNode(item.path, None, item.source_sha256)
            for item in base.modules
        }
        head_by_path = {
            item.path: FileNode(item.path, None, item.source_sha256)
            for item in head.modules
        }

    changes: list[FileChange] = []
    removed: list[tuple[str, FileNode]] = []
    added: list[tuple[str, FileNode]] = []
    for path in sorted(base_by_path.keys() | head_by_path.keys()):
        previous = base_by_path.get(path)
        current = head_by_path.get(path)
        if previous is None:
            added.append((path, current))
        elif current is None:
            removed.append((path, previous))
        elif previous.source_sha256 != current.source_sha256:
            changes.append(
                FileChange(
                    base_path=path,
                    head_path=path,
                    change="modified",
                    base_sha256=previous.source_sha256,
                    head_sha256=current.source_sha256,
                    base_size_bytes=previous.size_bytes,
                    head_size_bytes=current.size_bytes,
                )
            )

    removed_by_digest: dict[str, list[tuple[str, FileNode]]] = {}
    added_by_digest: dict[str, list[tuple[str, FileNode]]] = {}
    for path, item in removed:
        removed_by_digest.setdefault(item.source_sha256, []).append((path, item))
    for path, item in added:
        added_by_digest.setdefault(item.source_sha256, []).append((path, item))
    paired_removed: set[str] = set()
    paired_added: set[str] = set()
    for digest in sorted(removed_by_digest.keys() & added_by_digest.keys()):
        old_items = removed_by_digest[digest]
        new_items = added_by_digest[digest]
        if len(old_items) != 1 or len(new_items) != 1:
            continue
        old_path, old = old_items[0]
        new_path, new = new_items[0]
        changes.append(
            FileChange(
                base_path=old_path,
                head_path=new_path,
                change="renamed",
                base_sha256=digest,
                head_sha256=digest,
                base_size_bytes=old.size_bytes,
                head_size_bytes=new.size_bytes,
            )
        )
        paired_removed.add(old_path)
        paired_added.add(new_path)
    for path, item in removed:
        if path not in paired_removed:
            changes.append(
                FileChange(
                    path, None, "removed", item.source_sha256, None,
                    item.size_bytes, None,
                )
            )
    for path, item in added:
        if path not in paired_added:
            changes.append(
                FileChange(
                    None, path, "added", None, item.source_sha256,
                    None, item.size_bytes,
                )
            )
    return tuple(
        sorted(
            changes,
            key=lambda item: (item.head_path or item.base_path or "", item.change),
        )
    )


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


def _symbol_test_candidates(
    base: CodeGraph,
    head: CodeGraph,
    changed_symbols: tuple[SymbolChange, ...],
) -> tuple[SymbolTestImpactCandidate, ...]:
    changed_by_path: dict[str, set[str]] = {}
    for symbol in changed_symbols:
        # Import statements name module-level declarations; do not infer an
        # imported class as evidence for a changed method inside that class.
        if "." not in symbol.qualified_name:
            changed_by_path.setdefault(symbol.path, set()).add(symbol.qualified_name)

    grouped: dict[tuple[str, str, str], dict[RevisionSide, set[int]]] = {}
    for side, graph in (("base", base), ("head", head)):
        for edge in graph.import_edges:
            if (
                edge.resolution_status != "resolved"
                or edge.target_path is None
                or not _is_test_module(edge.source_path)
                or _is_test_module(edge.target_path)
            ):
                continue
            changed_names = changed_by_path.get(edge.target_path, set())
            imported_names = {name for name, _alias in edge.imported_names}
            for name in sorted(changed_names & imported_names):
                key = (edge.source_path, edge.target_path, name)
                grouped.setdefault(key, {"base": set(), "head": set()})[side].add(
                    edge.source_line
                )

    return tuple(
        SymbolTestImpactCandidate(
            test_path=test_path,
            changed_module_path=changed_path,
            changed_symbol=symbol_name,
            base_import_lines=tuple(sorted(sides["base"])),
            head_import_lines=tuple(sorted(sides["head"])),
        )
        for (test_path, changed_path, symbol_name), sides in sorted(grouped.items())
    )


def _test_call_candidates(
    base: CodeGraph,
    head: CodeGraph,
    changed_symbols: tuple[SymbolChange, ...],
) -> tuple[TestCallImpactCandidate, ...]:
    changed_by_path: dict[str, set[str]] = {}
    for symbol in changed_symbols:
        if "." not in symbol.qualified_name:
            changed_by_path.setdefault(symbol.path, set()).add(symbol.qualified_name)

    grouped: dict[tuple[str, str, str], dict[RevisionSide, dict[str, set[int]]]] = {}
    for side, graph in (("base", base), ("head", head)):
        modules_by_path = {module.path: module for module in graph.modules}
        for edge in graph.import_edges:
            if (
                edge.resolution_status != "resolved"
                or edge.target_path is None
                or not _is_test_module(edge.source_path)
                or _is_test_module(edge.target_path)
            ):
                continue
            changed_names = changed_by_path.get(edge.target_path, set())
            matching_imports = {
                alias or imported_name: imported_name
                for imported_name, alias in edge.imported_names
                if imported_name in changed_names
            }
            if not matching_imports:
                continue
            module = modules_by_path.get(edge.source_path)
            if module is None:
                continue
            for call in module.test_calls:
                if call.is_shadowed:
                    continue
                if edge.source_scope is not None and edge.source_scope != call.scope:
                    continue
                imported_name = matching_imports.get(call.called_name)
                if imported_name is None:
                    continue
                key = (edge.source_path, edge.target_path, imported_name)
                sides = grouped.setdefault(
                    key,
                    {
                        "base": {"imports": set(), "calls": set()},
                        "head": {"imports": set(), "calls": set()},
                    },
                )
                sides[side]["imports"].add(edge.source_line)
                sides[side]["calls"].add(call.line)

    return tuple(
        TestCallImpactCandidate(
            test_path=test_path,
            changed_module_path=changed_path,
            changed_symbol=symbol_name,
            base_import_lines=tuple(sorted(sides["base"]["imports"])),
            head_import_lines=tuple(sorted(sides["head"]["imports"])),
            base_call_lines=tuple(sorted(sides["base"]["calls"])),
            head_call_lines=tuple(sorted(sides["head"]["calls"])),
        )
        for (test_path, changed_path, symbol_name), sides in sorted(grouped.items())
    )


def _one_hop_test_call_paths(
    graph: CodeGraph,
    side: RevisionSide,
    changed_by_path: dict[str, set[str]],
) -> dict[tuple[str, str, str, str, str], dict[RevisionSide, dict[str, set[int]]]]:
    """Find test → imported function → imported changed function paths."""
    modules_by_path = {module.path: module for module in graph.modules}
    imports_by_source: dict[str, list[ImportEdge]] = {}
    for edge in graph.import_edges:
        if edge.resolution_status == "resolved" and edge.target_path is not None:
            imports_by_source.setdefault(edge.source_path, []).append(edge)

    grouped: dict[
        tuple[str, str, str, str, str], dict[RevisionSide, dict[str, set[int]]]
    ] = {}
    for test_module in graph.modules:
        if not _is_test_module(test_module.path):
            continue
        for test_call in test_module.test_calls:
            if test_call.is_shadowed:
                continue
            for test_import in imports_by_source.get(test_module.path, []):
                if (
                    _is_test_module(test_import.target_path or "")
                    or (test_import.source_scope is not None
                        and test_import.source_scope != test_call.scope)
                ):
                    continue
                intermediate = modules_by_path.get(test_import.target_path or "")
                if intermediate is None:
                    continue
                imported_intermediate = {
                    alias or name: name for name, alias in test_import.imported_names
                }.get(test_call.called_name)
                if imported_intermediate is None:
                    continue
                if not any(
                    symbol.kind == "function"
                    and symbol.qualified_name == imported_intermediate
                    for symbol in intermediate.symbols
                ):
                    continue

                for helper_call in intermediate.imported_calls:
                    if helper_call.is_shadowed:
                        continue
                    if helper_call.scope != imported_intermediate:
                        continue
                    for changed_import in imports_by_source.get(intermediate.path, []):
                        if (
                            changed_import.target_path is None
                            or changed_import.target_path == intermediate.path
                            or (changed_import.source_scope is not None
                                and changed_import.source_scope != helper_call.scope)
                        ):
                            continue
                        changed_names = changed_by_path.get(
                            changed_import.target_path, set()
                        )
                        matching_changed_name = {
                            alias or name: name
                            for name, alias in changed_import.imported_names
                            if name in changed_names
                        }.get(helper_call.called_name)
                        if matching_changed_name is None:
                            continue

                        key = (
                            test_module.path,
                            intermediate.path,
                            imported_intermediate,
                            changed_import.target_path,
                            matching_changed_name,
                        )
                        evidence = grouped.setdefault(
                            key,
                            {
                                "base": {
                                    "test_imports": set(),
                                    "test_calls": set(),
                                    "intermediate_imports": set(),
                                    "intermediate_calls": set(),
                                },
                                "head": {
                                    "test_imports": set(),
                                    "test_calls": set(),
                                    "intermediate_imports": set(),
                                    "intermediate_calls": set(),
                                },
                            },
                        )
                        evidence[side]["test_imports"].add(test_import.source_line)
                        evidence[side]["test_calls"].add(test_call.line)
                        evidence[side]["intermediate_imports"].add(
                            changed_import.source_line
                        )
                        evidence[side]["intermediate_calls"].add(helper_call.line)
    return grouped


def _test_call_path_candidates(
    base: CodeGraph,
    head: CodeGraph,
    changed_symbols: tuple[SymbolChange, ...],
) -> tuple[OneHopTestCallPathCandidate, ...]:
    changed_by_path: dict[str, set[str]] = {}
    for symbol in changed_symbols:
        if "." not in symbol.qualified_name:
            changed_by_path.setdefault(symbol.path, set()).add(symbol.qualified_name)

    grouped = _one_hop_test_call_paths(base, "base", changed_by_path)
    for key, sides in _one_hop_test_call_paths(head, "head", changed_by_path).items():
        target = grouped.setdefault(
            key,
            {
                "base": {
                    "test_imports": set(), "test_calls": set(),
                    "intermediate_imports": set(), "intermediate_calls": set(),
                },
                "head": {
                    "test_imports": set(), "test_calls": set(),
                    "intermediate_imports": set(), "intermediate_calls": set(),
                },
            },
        )
        for evidence_type, lines in sides["head"].items():
            target["head"][evidence_type].update(lines)

    return tuple(
        OneHopTestCallPathCandidate(
            test_path=test_path,
            intermediate_module_path=intermediate_path,
            intermediate_symbol=intermediate_symbol,
            changed_module_path=changed_path,
            changed_symbol=changed_symbol,
            base_test_import_lines=tuple(sorted(sides["base"]["test_imports"])),
            head_test_import_lines=tuple(sorted(sides["head"]["test_imports"])),
            base_test_call_lines=tuple(sorted(sides["base"]["test_calls"])),
            head_test_call_lines=tuple(sorted(sides["head"]["test_calls"])),
            base_intermediate_import_lines=tuple(
                sorted(sides["base"]["intermediate_imports"])
            ),
            head_intermediate_import_lines=tuple(
                sorted(sides["head"]["intermediate_imports"])
            ),
            base_intermediate_call_lines=tuple(
                sorted(sides["base"]["intermediate_calls"])
            ),
            head_intermediate_call_lines=tuple(
                sorted(sides["head"]["intermediate_calls"])
            ),
        )
        for (test_path, intermediate_path, intermediate_symbol, changed_path, changed_symbol), sides
        in sorted(grouped.items())
    )


def _two_hop_test_call_paths(
    graph: CodeGraph,
    side: RevisionSide,
    changed_by_path: dict[str, set[str]],
) -> dict[tuple[str, str, str, str, str, str, str], dict[RevisionSide, dict[str, set[int]]]]:
    """Find test → function → function → changed function paths."""
    modules_by_path = {module.path: module for module in graph.modules}
    imports_by_source: dict[str, list[ImportEdge]] = {}
    for edge in graph.import_edges:
        if edge.resolution_status == "resolved" and edge.target_path is not None:
            imports_by_source.setdefault(edge.source_path, []).append(edge)

    grouped: dict[tuple[str, str, str, str, str, str, str], dict[RevisionSide, dict[str, set[int]]]] = {}
    evidence_names = ("test_imports", "test_calls", "first_imports", "first_calls", "second_imports", "second_calls")
    for test_module in graph.modules:
        if not _is_test_module(test_module.path):
            continue
        for test_call in test_module.test_calls:
            if test_call.is_shadowed:
                continue
            for test_import in imports_by_source.get(test_module.path, []):
                if (_is_test_module(test_import.target_path or "") or
                    (test_import.source_scope is not None and test_import.source_scope != test_call.scope)):
                    continue
                first_module = modules_by_path.get(test_import.target_path or "")
                if first_module is None:
                    continue
                first_symbol = {alias or name: name for name, alias in test_import.imported_names}.get(test_call.called_name)
                if first_symbol is None or not any(
                    symbol.kind == "function" and symbol.qualified_name == first_symbol
                    for symbol in first_module.symbols
                ):
                    continue
                for first_call in first_module.imported_calls:
                    if first_call.is_shadowed or first_call.scope != first_symbol:
                        continue
                    for first_import in imports_by_source.get(first_module.path, []):
                        if (first_import.target_path is None or first_import.target_path == first_module.path or
                            (first_import.source_scope is not None and first_import.source_scope != first_call.scope)):
                            continue
                        second_module = modules_by_path.get(first_import.target_path)
                        if second_module is None or _is_test_module(second_module.path):
                            continue
                        second_symbol = {alias or name: name for name, alias in first_import.imported_names}.get(first_call.called_name)
                        if second_symbol is None or not any(
                            symbol.kind == "function" and symbol.qualified_name == second_symbol
                            for symbol in second_module.symbols
                        ):
                            continue
                        for second_call in second_module.imported_calls:
                            if second_call.is_shadowed or second_call.scope != second_symbol:
                                continue
                            for second_import in imports_by_source.get(second_module.path, []):
                                if (second_import.target_path is None or second_import.target_path == second_module.path or
                                    (second_import.source_scope is not None and second_import.source_scope != second_call.scope)):
                                    continue
                                changed_names = changed_by_path.get(second_import.target_path, set())
                                changed_symbol = {
                                    alias or name: name for name, alias in second_import.imported_names
                                    if name in changed_names
                                }.get(second_call.called_name)
                                if changed_symbol is None:
                                    continue
                                key = (test_module.path, first_module.path, first_symbol,
                                       second_module.path, second_symbol, second_import.target_path, changed_symbol)
                                sides = grouped.setdefault(key, {
                                    "base": {name: set() for name in evidence_names},
                                    "head": {name: set() for name in evidence_names},
                                })[side]
                                sides["test_imports"].add(test_import.source_line)
                                sides["test_calls"].add(test_call.line)
                                sides["first_imports"].add(first_import.source_line)
                                sides["first_calls"].add(first_call.line)
                                sides["second_imports"].add(second_import.source_line)
                                sides["second_calls"].add(second_call.line)
    return grouped


def _two_hop_test_call_path_candidates(
    base: CodeGraph,
    head: CodeGraph,
    changed_symbols: tuple[SymbolChange, ...],
) -> tuple[TwoHopTestCallPathCandidate, ...]:
    changed_by_path: dict[str, set[str]] = {}
    for symbol in changed_symbols:
        if "." not in symbol.qualified_name:
            changed_by_path.setdefault(symbol.path, set()).add(symbol.qualified_name)
    grouped = _two_hop_test_call_paths(base, "base", changed_by_path)
    evidence_names = ("test_imports", "test_calls", "first_imports", "first_calls", "second_imports", "second_calls")
    for key, sides in _two_hop_test_call_paths(head, "head", changed_by_path).items():
        target = grouped.setdefault(key, {
            "base": {name: set() for name in evidence_names},
            "head": {name: set() for name in evidence_names},
        })
        for evidence_type, lines in sides["head"].items():
            target["head"][evidence_type].update(lines)
    result = []
    for key, sides in sorted(grouped.items()):
        result.append(TwoHopTestCallPathCandidate(
            test_path=key[0], first_intermediate_module_path=key[1], first_intermediate_symbol=key[2],
            second_intermediate_module_path=key[3], second_intermediate_symbol=key[4],
            changed_module_path=key[5], changed_symbol=key[6],
            base_test_import_lines=tuple(sorted(sides["base"]["test_imports"])),
            head_test_import_lines=tuple(sorted(sides["head"]["test_imports"])),
            base_test_call_lines=tuple(sorted(sides["base"]["test_calls"])),
            head_test_call_lines=tuple(sorted(sides["head"]["test_calls"])),
            base_first_intermediate_import_lines=tuple(sorted(sides["base"]["first_imports"])),
            head_first_intermediate_import_lines=tuple(sorted(sides["head"]["first_imports"])),
            base_first_intermediate_call_lines=tuple(sorted(sides["base"]["first_calls"])),
            head_first_intermediate_call_lines=tuple(sorted(sides["head"]["first_calls"])),
            base_second_intermediate_import_lines=tuple(sorted(sides["base"]["second_imports"])),
            head_second_intermediate_import_lines=tuple(sorted(sides["head"]["second_imports"])),
            base_second_intermediate_call_lines=tuple(sorted(sides["base"]["second_calls"])),
            head_second_intermediate_call_lines=tuple(sorted(sides["head"]["second_calls"])),
        ))
    return tuple(result)


def _api_impact_candidates(
    base: CodeGraph,
    head: CodeGraph,
    changed_symbols: tuple[SymbolChange, ...],
) -> tuple[ApiImpactCandidate, ...]:
    changed = {
        (symbol.path, symbol.qualified_name): symbol
        for symbol in changed_symbols
        if symbol.kind == "function"
    }
    grouped: dict[tuple[str, str, str, str], dict[RevisionSide, dict[str, set[int]]]] = {}
    for side, graph in (("base", base), ("head", head)):
        symbols_by_path = {
            module.path: {symbol.qualified_name: symbol for symbol in module.symbols}
            for module in graph.modules
        }
        for module in graph.modules:
            for route in module.routes:
                identity = (module.path, route.handler)
                if identity not in changed:
                    continue
                key = (route.method, route.path, module.path, route.handler)
                evidence = grouped.setdefault(
                    key,
                    {
                        "base": {"routes": set(), "handlers": set()},
                        "head": {"routes": set(), "handlers": set()},
                    },
                )[side]
                evidence["routes"].add(route.line)
                symbol = symbols_by_path.get(module.path, {}).get(route.handler)
                if symbol is not None:
                    evidence["handlers"].add(symbol.start_line)
    return tuple(
        ApiImpactCandidate(
            method=method,
            route_path=route_path,
            handler_path=handler_path,
            handler_symbol=handler_symbol,
            base_route_lines=tuple(sorted(sides["base"]["routes"])),
            head_route_lines=tuple(sorted(sides["head"]["routes"])),
            base_handler_lines=tuple(sorted(sides["base"]["handlers"])),
            head_handler_lines=tuple(sorted(sides["head"]["handlers"])),
        )
        for (method, route_path, handler_path, handler_symbol), sides
        in sorted(grouped.items())
    )


def _documentation_impact_candidates(
    base: CodeGraph,
    head: CodeGraph,
    changed_symbols: tuple[SymbolChange, ...],
) -> tuple[DocumentationImpactCandidate, ...]:
    all_symbol_paths: dict[str, set[tuple[str, str]]] = {}
    for graph in (base, head):
        for module in graph.modules:
            for symbol in module.symbols:
                all_symbol_paths.setdefault(symbol.name, set()).add(
                    (module.path, symbol.qualified_name)
                )
    changed = {
        (symbol.path, symbol.qualified_name): symbol
        for symbol in changed_symbols
    }
    grouped: dict[tuple[str, str, str], dict[RevisionSide, set[int]]] = {}
    for side, graph in (("base", base), ("head", head)):
        module_names = {module.path: module.module_name for module in graph.modules}
        for reference in graph.documentation_references:
            for (path, qualified_name) in changed:
                fully_qualified_name = f"{module_names.get(path, '')}.{qualified_name}"
                short_name = qualified_name.rsplit(".", maxsplit=1)[-1]
                exact = reference.symbol_name == fully_qualified_name
                unambiguous_short_name = (
                    reference.symbol_name == short_name
                    and len(all_symbol_paths.get(short_name, ())) == 1
                )
                if not exact and not unambiguous_short_name:
                    continue
                key = (reference.path, path, qualified_name)
                grouped.setdefault(key, {"base": set(), "head": set()})[side].add(
                    reference.line
                )
    return tuple(
        DocumentationImpactCandidate(
            documentation_path=documentation_path,
            changed_module_path=changed_path,
            changed_symbol=symbol,
            base_reference_lines=tuple(sorted(sides["base"])),
            head_reference_lines=tuple(sorted(sides["head"])),
        )
        for (documentation_path, changed_path, symbol), sides in sorted(grouped.items())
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
    symbol_changes = _symbol_changes(base, head)
    return ChangeImpactReport(
        repository_id=base.repository_id,
        base_commit_sha=base.commit_sha,
        head_commit_sha=head.commit_sha,
        changed_files=_file_changes(base, head),
        changed_modules=modules,
        changed_symbols=symbol_changes,
        import_impacts=tuple(impacts),
        test_candidates=_test_candidates(impacts),
        symbol_test_candidates=_symbol_test_candidates(base, head, symbol_changes),
        test_call_candidates=_test_call_candidates(base, head, symbol_changes),
        test_call_path_candidates=_test_call_path_candidates(
            base, head, symbol_changes
        ),
        test_call_two_hop_candidates=_two_hop_test_call_path_candidates(
            base, head, symbol_changes
        ),
        api_candidates=_api_impact_candidates(base, head, symbol_changes),
        documentation_candidates=_documentation_impact_candidates(
            base, head, symbol_changes
        ),
    )
