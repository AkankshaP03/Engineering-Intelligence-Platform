"""Compare two revision graphs and report static import impact evidence."""

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from engineering_intelligence.graph.imports import (
    CodeGraph,
    FileNode,
    ImportEdge,
    ModuleNode,
)
from engineering_intelligence.parsing.python_ast import CallReference, ParsedSymbol
from engineering_intelligence.parsing.python_ast import is_test_module as _is_test_module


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
class ReexportTestImpactCandidate:
    """A test that reaches a changed declaration through a package re-export.

    Covers ``from pkg import Thing`` and ``import pkg`` + ``pkg.Thing`` when
    ``pkg`` re-exports ``Thing`` (explicitly or with ``*``) from the module
    that declares it. Lines are the test's import or attribute-read lines.
    """

    test_path: str
    export_module_path: str
    exported_name: str
    changed_module_path: str
    changed_symbol: str
    base_reference_lines: tuple[int, ...]
    head_reference_lines: tuple[int, ...]


@dataclass(frozen=True)
class MethodTestImpactCandidate:
    """A test that reads a changed method's name and reaches its class.

    The test reaches ``reached_class`` (by import or package export), which is
    ``changed_class`` or a subclass of it, and reads ``.<changed_method>`` on
    some object. Receivers are not typed: this is name-level evidence.
    """

    test_path: str
    changed_module_path: str
    changed_class: str
    changed_method: str
    reached_class_path: str
    reached_class: str
    base_member_lines: tuple[int, ...]
    head_member_lines: tuple[int, ...]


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
    reexport_test_candidates: tuple[ReexportTestImpactCandidate, ...] = ()
    method_test_candidates: tuple[MethodTestImpactCandidate, ...] = ()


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


@dataclass(frozen=True)
class _SideIndex:
    """Lookup tables for one revision graph, built once per comparison."""

    modules: tuple[ModuleNode, ...]
    modules_by_path: dict[str, ModuleNode]
    resolved_imports: dict[str, tuple[ImportEdge, ...]]
    calls_in_scope: dict[tuple[str, str], tuple[CallReference, ...]]
    paths_by_module: dict[str, str]


def _unique_module_paths(graph: CodeGraph) -> dict[str, str]:
    """Module name to path, keeping only names that map to exactly one file."""
    seen: dict[str, list[str]] = {}
    for edge in graph.import_edges:
        if edge.resolution_status == "resolved" and edge.target_path is not None:
            seen.setdefault(edge.requested_module, []).append(edge.target_path)
    for module in graph.modules:
        seen.setdefault(module.module_name, []).append(module.path)
    return {name: paths[0] for name, paths in seen.items() if len(set(paths)) == 1}


def _side_index(graph: CodeGraph) -> _SideIndex:
    resolved: dict[str, list[ImportEdge]] = {}
    for edge in graph.import_edges:
        if edge.resolution_status == "resolved" and edge.target_path is not None:
            resolved.setdefault(edge.source_path, []).append(edge)
    calls: dict[tuple[str, str], list[CallReference]] = {}
    for module in graph.modules:
        for call in module.imported_calls:
            if not call.is_shadowed:
                calls.setdefault((module.path, call.scope), []).append(call)
    return _SideIndex(
        modules=graph.modules,
        modules_by_path={module.path: module for module in graph.modules},
        resolved_imports={path: tuple(edges) for path, edges in resolved.items()},
        calls_in_scope={key: tuple(items) for key, items in calls.items()},
        paths_by_module=_unique_module_paths(graph),
    )


def _changed_top_level_by_path(
    changed_symbols: tuple[SymbolChange, ...],
) -> dict[str, frozenset[str]]:
    # Import statements name module-level declarations; do not infer an
    # imported class as evidence for a changed method inside that class.
    grouped: dict[str, set[str]] = {}
    for symbol in changed_symbols:
        if "." not in symbol.qualified_name:
            grouped.setdefault(symbol.path, set()).add(symbol.qualified_name)
    return {path: frozenset(names) for path, names in grouped.items()}


def _bound_names(
    edge: ImportEdge, allowed: frozenset[str] | None = None
) -> dict[str, str]:
    """Map each local name an import binds to the imported declaration name."""
    return {
        alias or name: name
        for name, alias in edge.imported_names
        if allowed is None or name in allowed
    }


def _import_visible_in(edge: ImportEdge, scope: str) -> bool:
    return edge.source_scope is None or edge.source_scope == scope


def _new_sides(slot_count: int) -> dict[RevisionSide, list[tuple[set[int], set[int]]]]:
    return {
        "base": [(set(), set()) for _ in range(slot_count)],
        "head": [(set(), set()) for _ in range(slot_count)],
    }


def _lines(values: set[int]) -> tuple[int, ...]:
    return tuple(sorted(values))


def _test_import_edges(index: _SideIndex):
    """Resolved imports from recognized test modules into non-test modules."""
    for source_path, edges in index.resolved_imports.items():
        if not _is_test_module(source_path):
            continue
        for edge in edges:
            if not _is_test_module(edge.target_path or ""):
                yield edge


def _symbol_test_candidates(
    indexes: dict[RevisionSide, _SideIndex],
    changed_by_path: dict[str, frozenset[str]],
) -> tuple[SymbolTestImpactCandidate, ...]:
    grouped: dict[tuple[str, str, str], dict[RevisionSide, set[int]]] = {}
    for side, index in indexes.items():
        for edge in _test_import_edges(index):
            changed_names = changed_by_path.get(edge.target_path or "", frozenset())
            imported_names = {name for name, _alias in edge.imported_names}
            for name in sorted(changed_names & imported_names):
                key = (edge.source_path, edge.target_path or "", name)
                grouped.setdefault(key, {"base": set(), "head": set()})[side].add(
                    edge.source_line
                )

    return tuple(
        SymbolTestImpactCandidate(
            test_path=test_path,
            changed_module_path=changed_path,
            changed_symbol=symbol_name,
            base_import_lines=_lines(sides["base"]),
            head_import_lines=_lines(sides["head"]),
        )
        for (test_path, changed_path, symbol_name), sides in sorted(grouped.items())
    )


# Re-export chains in real packages are short (``pkg/__init__`` to
# ``pkg/_impl``, sometimes through one sub-package); the bound keeps cyclic or
# pathological export graphs cheap.
_MAX_EXPORT_DEPTH = 4


def _is_symbol_import(edge: ImportEdge) -> bool:
    """``from X import a`` (names are declarations), not ``import X``."""
    return edge.import_module is not None or edge.relative_level > 0


def _resolve_export(
    index: _SideIndex,
    path: str,
    name: str,
    changed_by_path: dict[str, frozenset[str]],
    seen: frozenset[tuple[str, str]] = frozenset(),
) -> tuple[str, str] | None:
    """Follow module-level ``from X import name`` re-exports to a changed declaration.

    Returns ``(declaring_path, declared_name)`` only when the chain ends at a
    changed top-level declaration. Declarations in ``path`` itself win over
    re-exports, matching Python's name binding when a module defines a name.
    """
    if name in changed_by_path.get(path, frozenset()):
        return path, name
    if len(seen) >= _MAX_EXPORT_DEPTH or (path, name) in seen:
        return None
    module = index.modules_by_path.get(path)
    if module is not None and any(symbol.qualified_name == name for symbol in module.symbols):
        return None
    seen = seen | {(path, name)}
    star_targets: list[str] = []
    for edge in index.resolved_imports.get(path, ()):
        if edge.source_scope is not None or not _is_symbol_import(edge):
            continue
        for imported, alias in edge.imported_names:
            if imported == "*":
                star_targets.append(edge.target_path or "")
            elif (alias or imported) == name:
                return _resolve_export(index, edge.target_path or "", imported, changed_by_path, seen)
    for target in star_targets:
        found = _resolve_export(index, target, name, changed_by_path, seen)
        if found is not None:
            return found
    return None


def _declares(index: _SideIndex, path: str, name: str) -> bool:
    module = index.modules_by_path.get(path)
    return module is not None and any(symbol.qualified_name == name for symbol in module.symbols)


def _declaration_of(
    index: _SideIndex,
    path: str,
    name: str,
    seen: frozenset[tuple[str, str]] = frozenset(),
) -> tuple[str, str] | None:
    """Where top-level ``name``, as visible in module ``path``, is declared.

    Follows module-level ``from X import name`` bindings (aliases and ``*``)
    with the same depth bound and cycle guard as export resolution.
    """
    if _declares(index, path, name):
        return path, name
    if len(seen) >= _MAX_EXPORT_DEPTH or (path, name) in seen:
        return None
    seen = seen | {(path, name)}
    star_targets: list[str] = []
    for edge in index.resolved_imports.get(path, ()):
        if edge.source_scope is not None or not _is_symbol_import(edge):
            continue
        for imported, alias in edge.imported_names:
            if imported == "*":
                star_targets.append(edge.target_path or "")
            elif (alias or imported) == name:
                return _declaration_of(index, edge.target_path or "", imported, seen)
    for target in star_targets:
        found = _declaration_of(index, target, name, seen)
        if found is not None:
            return found
    return None


def _resolve_dotted(index: _SideIndex, path: str, dotted: str) -> tuple[str, str] | None:
    """Resolve ``Name`` or ``module_alias.Name`` as written in module ``path``."""
    if "." not in dotted:
        return _declaration_of(index, path, dotted)
    binding, _, name = dotted.rpartition(".")
    for edge in index.resolved_imports.get(path, ()):
        if edge.source_scope is not None:
            continue
        for imported, alias in edge.imported_names:
            if (alias or imported) != binding:
                continue
            if not _is_symbol_import(edge):
                return _declaration_of(index, edge.target_path or "", name)
            # ``from pkg import submodule`` binds a module, not a declaration.
            submodule = index.paths_by_module.get(f"{edge.requested_module}.{imported}")
            if submodule is not None:
                return _declaration_of(index, submodule, name)
    return None


_MAX_CLASS_DEPTH = 8


def _class_ancestors(index: _SideIndex) -> dict[tuple[str, str], frozenset[tuple[str, str]]]:
    """Map each top-level class to itself plus its resolvable in-repo ancestors."""
    direct: dict[tuple[str, str], tuple[tuple[str, str], ...]] = {}
    for module in index.modules:
        for symbol in module.symbols:
            if symbol.kind != "class" or "." in symbol.qualified_name:
                continue
            resolved = (_resolve_dotted(index, module.path, base) for base in symbol.bases)
            direct[(module.path, symbol.qualified_name)] = tuple(
                item for item in resolved if item is not None
            )
    ancestors: dict[tuple[str, str], frozenset[tuple[str, str]]] = {}
    for key in direct:
        found = {key}
        frontier = [key]
        for _depth in range(_MAX_CLASS_DEPTH):
            frontier = [base for item in frontier for base in direct.get(item, ()) if base not in found]
            if not frontier:
                break
            found.update(frontier)
        ancestors[key] = frozenset(found)
    return ancestors


def _changed_methods_by_class(
    changed_symbols: tuple[SymbolChange, ...],
) -> dict[tuple[str, str], frozenset[str]]:
    # Dunder methods are reached implicitly (construction, operators), never
    # by reading the name, so they stay class-level evidence only.
    grouped: dict[tuple[str, str], set[str]] = {}
    for symbol in changed_symbols:
        parts = symbol.qualified_name.split(".")
        if symbol.kind != "function" or len(parts) != 2 or parts[1].startswith("__"):
            continue
        grouped.setdefault((symbol.path, parts[0]), set()).add(parts[1])
    return {key: frozenset(names) for key, names in grouped.items()}


def _classes_reached_by_test(index: _SideIndex, test_path: str) -> set[tuple[str, str]]:
    module = index.modules_by_path.get(test_path)
    reached: set[tuple[str, str]] = set()
    for edge in index.resolved_imports.get(test_path, ()):
        target = edge.target_path or ""
        if _is_symbol_import(edge):
            names = [name for name, _alias in edge.imported_names if name != "*"]
        else:
            bindings = {
                alias or name
                for name, alias in edge.imported_names
                if alias is not None or "." not in name
            }
            names = [
                reference.attribute
                for reference in (module.attribute_references if module else ())
                if reference.base_name in bindings
                and _scope_visible(edge.source_scope, reference.scope)
            ]
        for name in names:
            found = _declaration_of(index, target, name)
            if found is not None:
                reached.add(found)
    return reached


def _method_test_candidates(
    indexes: dict[RevisionSide, _SideIndex],
    changed_symbols: tuple[SymbolChange, ...],
) -> tuple[MethodTestImpactCandidate, ...]:
    changed_methods = _changed_methods_by_class(changed_symbols)
    if not changed_methods:
        return ()
    grouped: dict[tuple[str, str, str, str, str, str], dict[RevisionSide, set[int]]] = {}
    for side, index in indexes.items():
        ancestors = _class_ancestors(index)
        for module in index.modules:
            if not _is_test_module(module.path) or not module.member_reads:
                continue
            reads = {read.attribute: read.line for read in module.member_reads}
            for reached in _classes_reached_by_test(index, module.path):
                for owner in ancestors.get(reached, frozenset({reached})):
                    for method in changed_methods.get(owner, frozenset()):
                        line = reads.get(method)
                        if line is None:
                            continue
                        key = (module.path, owner[0], owner[1], method, reached[0], reached[1])
                        grouped.setdefault(key, {"base": set(), "head": set()})[side].add(line)
    return tuple(
        MethodTestImpactCandidate(
            test_path=test_path,
            changed_module_path=changed_path,
            changed_class=changed_class,
            changed_method=method,
            reached_class_path=reached_path,
            reached_class=reached_class,
            base_member_lines=_lines(sides["base"]),
            head_member_lines=_lines(sides["head"]),
        )
        for (test_path, changed_path, changed_class, method, reached_path, reached_class), sides in sorted(
            grouped.items()
        )
    )


def _scope_visible(edge_scope: str | None, reference_scope: str | None) -> bool:
    if edge_scope is None:
        return True
    if reference_scope is None:
        return False
    return reference_scope == edge_scope or reference_scope.startswith(edge_scope + ".")


def _reexport_test_candidates(
    indexes: dict[RevisionSide, _SideIndex],
    changed_by_path: dict[str, frozenset[str]],
) -> tuple[ReexportTestImpactCandidate, ...]:
    grouped: dict[tuple[str, str, str, str, str], dict[RevisionSide, set[int]]] = {}

    def record(side, test_path, export_path, exported, found, line):
        changed_path, changed_name = found
        if changed_path == export_path:
            return  # direct declaration: already a symbol or module import signal
        key = (test_path, export_path, exported, changed_path, changed_name)
        grouped.setdefault(key, {"base": set(), "head": set()})[side].add(line)

    for side, index in indexes.items():
        for edge in _test_import_edges(index):
            target = edge.target_path or ""
            if _is_symbol_import(edge):
                for name, _alias in edge.imported_names:
                    if name == "*":
                        continue
                    found = _resolve_export(index, target, name, changed_by_path)
                    if found is not None:
                        record(side, edge.source_path, target, name, found, edge.source_line)
                continue
            # ``import pkg`` / ``import pkg as p``: follow ``p.Name`` reads.
            # ``import a.b`` binds ``a``, which is a different module; skip it.
            for name, alias in edge.imported_names:
                if alias is None and "." in name:
                    continue
                binding = alias or name
                module = index.modules_by_path.get(edge.source_path)
                for reference in module.attribute_references if module else ():
                    if reference.base_name != binding or not _scope_visible(
                        edge.source_scope, reference.scope
                    ):
                        continue
                    found = _resolve_export(index, target, reference.attribute, changed_by_path)
                    if found is not None:
                        record(side, edge.source_path, target, reference.attribute, found, reference.line)

    return tuple(
        ReexportTestImpactCandidate(
            test_path=test_path,
            export_module_path=export_path,
            exported_name=exported,
            changed_module_path=changed_path,
            changed_symbol=changed_name,
            base_reference_lines=_lines(sides["base"]),
            head_reference_lines=_lines(sides["head"]),
        )
        for (test_path, export_path, exported, changed_path, changed_name), sides in sorted(
            grouped.items()
        )
    )


def _test_call_candidates(
    indexes: dict[RevisionSide, _SideIndex],
    changed_by_path: dict[str, frozenset[str]],
) -> tuple[TestCallImpactCandidate, ...]:
    grouped: dict[tuple[str, str, str], dict[RevisionSide, list[tuple[set[int], set[int]]]]] = {}
    for side, index in indexes.items():
        for edge in _test_import_edges(index):
            matching_imports = _bound_names(
                edge, changed_by_path.get(edge.target_path or "", frozenset())
            )
            if not matching_imports:
                continue
            module = index.modules_by_path.get(edge.source_path)
            if module is None:
                continue
            for call in module.test_calls:
                if call.is_shadowed or not _import_visible_in(edge, call.scope):
                    continue
                imported_name = matching_imports.get(call.called_name)
                if imported_name is None:
                    continue
                key = (edge.source_path, edge.target_path or "", imported_name)
                imports, calls = grouped.setdefault(key, _new_sides(1))[side][0]
                imports.add(edge.source_line)
                calls.add(call.line)

    return tuple(
        TestCallImpactCandidate(
            test_path=test_path,
            changed_module_path=changed_path,
            changed_symbol=symbol_name,
            base_import_lines=_lines(sides["base"][0][0]),
            head_import_lines=_lines(sides["head"][0][0]),
            base_call_lines=_lines(sides["base"][0][1]),
            head_call_lines=_lines(sides["head"][0][1]),
        )
        for (test_path, changed_path, symbol_name), sides in sorted(grouped.items())
    )


# --- Test call paths through imported intermediate functions -----------------
#
# A path is: test function --call--> imported top-level function (intermediate
# 1) --call--> ... --call--> imported changed top-level declaration. Every hop
# needs a resolved import edge visible in the calling scope plus an unshadowed
# simple-name call. Intermediates must be functions in non-test modules. Each
# hop contributes an (import line, call line) evidence slot.

_Hop = tuple[int, int]  # (import line, call line)


def _function_target(
    index: _SideIndex, edge: ImportEdge, called_name: str
) -> tuple[ModuleNode, str] | None:
    module = index.modules_by_path.get(edge.target_path or "")
    if module is None or _is_test_module(module.path):
        return None
    symbol = _bound_names(edge).get(called_name)
    if symbol is None or not any(
        item.kind == "function" and item.qualified_name == symbol
        for item in module.symbols
    ):
        return None
    return module, symbol


def _outgoing_calls(index: _SideIndex, module: ModuleNode, symbol: str):
    """Imported-name calls inside ``symbol`` with the import edges that bind them."""
    for call in index.calls_in_scope.get((module.path, symbol), ()):
        for edge in index.resolved_imports.get(module.path, ()):
            if edge.target_path == module.path or not _import_visible_in(edge, call.scope):
                continue
            yield call, edge


def _chains_from(
    index: _SideIndex,
    changed_by_path: dict[str, frozenset[str]],
    module: ModuleNode,
    symbol: str,
    remaining_intermediates: int,
):
    """Yield (hops, later intermediates, changed path, changed symbol) from a function."""
    for call, edge in _outgoing_calls(index, module, symbol):
        hop: _Hop = (edge.source_line, call.line)
        if remaining_intermediates == 0:
            changed = _bound_names(
                edge, changed_by_path.get(edge.target_path or "", frozenset())
            ).get(call.called_name)
            if changed is not None:
                yield (hop,), (), edge.target_path or "", changed
            continue
        target = _function_target(index, edge, call.called_name)
        if target is None:
            continue
        next_module, next_symbol = target
        for hops, nodes, changed_path, changed in _chains_from(
            index, changed_by_path, next_module, next_symbol, remaining_intermediates - 1
        ):
            yield (hop, *hops), ((next_module.path, next_symbol), *nodes), changed_path, changed


def _grouped_test_call_paths(
    indexes: dict[RevisionSide, _SideIndex],
    changed_by_path: dict[str, frozenset[str]],
    intermediates: int,
) -> dict[tuple[str, ...], dict[RevisionSide, list[tuple[set[int], set[int]]]]]:
    """Group exactly-``intermediates``-deep paths with per-hop line evidence."""
    grouped: dict[tuple[str, ...], dict[RevisionSide, list[tuple[set[int], set[int]]]]] = {}
    for side, index in indexes.items():
        for test_module in index.modules:
            if not _is_test_module(test_module.path):
                continue
            for test_call in test_module.test_calls:
                if test_call.is_shadowed:
                    continue
                for test_import in index.resolved_imports.get(test_module.path, ()):
                    if not _import_visible_in(test_import, test_call.scope):
                        continue
                    first = _function_target(index, test_import, test_call.called_name)
                    if first is None:
                        continue
                    first_module, first_symbol = first
                    for hops, nodes, changed_path, changed in _chains_from(
                        index, changed_by_path, first_module, first_symbol, intermediates - 1
                    ):
                        path_nodes = ((first_module.path, first_symbol), *nodes)
                        key = (
                            test_module.path,
                            *(part for node in path_nodes for part in node),
                            changed_path,
                            changed,
                        )
                        slots = grouped.setdefault(key, _new_sides(intermediates + 1))[side]
                        for (imports, calls), (import_line, call_line) in zip(
                            slots,
                            ((test_import.source_line, test_call.line), *hops),
                            strict=True,
                        ):
                            imports.add(import_line)
                            calls.add(call_line)
    return grouped


def _test_call_path_candidates(
    indexes: dict[RevisionSide, _SideIndex],
    changed_by_path: dict[str, frozenset[str]],
) -> tuple[OneHopTestCallPathCandidate, ...]:
    grouped = _grouped_test_call_paths(indexes, changed_by_path, intermediates=1)
    return tuple(
        OneHopTestCallPathCandidate(
            test_path=test_path,
            intermediate_module_path=intermediate_path,
            intermediate_symbol=intermediate_symbol,
            changed_module_path=changed_path,
            changed_symbol=changed_symbol,
            base_test_import_lines=_lines(sides["base"][0][0]),
            head_test_import_lines=_lines(sides["head"][0][0]),
            base_test_call_lines=_lines(sides["base"][0][1]),
            head_test_call_lines=_lines(sides["head"][0][1]),
            base_intermediate_import_lines=_lines(sides["base"][1][0]),
            head_intermediate_import_lines=_lines(sides["head"][1][0]),
            base_intermediate_call_lines=_lines(sides["base"][1][1]),
            head_intermediate_call_lines=_lines(sides["head"][1][1]),
        )
        for (
            test_path, intermediate_path, intermediate_symbol, changed_path, changed_symbol
        ), sides in sorted(grouped.items())
    )


def _two_hop_test_call_path_candidates(
    indexes: dict[RevisionSide, _SideIndex],
    changed_by_path: dict[str, frozenset[str]],
) -> tuple[TwoHopTestCallPathCandidate, ...]:
    grouped = _grouped_test_call_paths(indexes, changed_by_path, intermediates=2)
    return tuple(
        TwoHopTestCallPathCandidate(
            test_path=key[0],
            first_intermediate_module_path=key[1],
            first_intermediate_symbol=key[2],
            second_intermediate_module_path=key[3],
            second_intermediate_symbol=key[4],
            changed_module_path=key[5],
            changed_symbol=key[6],
            base_test_import_lines=_lines(sides["base"][0][0]),
            head_test_import_lines=_lines(sides["head"][0][0]),
            base_test_call_lines=_lines(sides["base"][0][1]),
            head_test_call_lines=_lines(sides["head"][0][1]),
            base_first_intermediate_import_lines=_lines(sides["base"][1][0]),
            head_first_intermediate_import_lines=_lines(sides["head"][1][0]),
            base_first_intermediate_call_lines=_lines(sides["base"][1][1]),
            head_first_intermediate_call_lines=_lines(sides["head"][1][1]),
            base_second_intermediate_import_lines=_lines(sides["base"][2][0]),
            head_second_intermediate_import_lines=_lines(sides["head"][2][0]),
            base_second_intermediate_call_lines=_lines(sides["base"][2][1]),
            head_second_intermediate_call_lines=_lines(sides["head"][2][1]),
        )
        for key, sides in sorted(grouped.items())
    )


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
    changed_by_path = _changed_top_level_by_path(symbol_changes)
    indexes: dict[RevisionSide, _SideIndex] = {
        "base": _side_index(base),
        "head": _side_index(head),
    }
    return ChangeImpactReport(
        repository_id=base.repository_id,
        base_commit_sha=base.commit_sha,
        head_commit_sha=head.commit_sha,
        changed_files=_file_changes(base, head),
        changed_modules=modules,
        changed_symbols=symbol_changes,
        import_impacts=tuple(impacts),
        test_candidates=_test_candidates(impacts),
        symbol_test_candidates=_symbol_test_candidates(indexes, changed_by_path),
        test_call_candidates=_test_call_candidates(indexes, changed_by_path),
        test_call_path_candidates=_test_call_path_candidates(indexes, changed_by_path),
        test_call_two_hop_candidates=_two_hop_test_call_path_candidates(
            indexes, changed_by_path
        ),
        api_candidates=_api_impact_candidates(base, head, symbol_changes),
        documentation_candidates=_documentation_impact_candidates(
            base, head, symbol_changes
        ),
        reexport_test_candidates=_reexport_test_candidates(indexes, changed_by_path),
        method_test_candidates=_method_test_candidates(indexes, symbol_changes),
    )
