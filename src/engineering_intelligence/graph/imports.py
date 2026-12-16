"""Resolve parser import facts into a revision-scoped module graph."""

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.parsing.python_ast import (
    AttributeReference,
    MemberRead,
    CallReference,
    DocumentationReference,
    ImportReference,
    ParseDiagnostic,
    ParsedSnapshot,
    ParsedSymbol,
    RouteReference,
)


ResolutionStatus = Literal[
    "resolved",
    "not_in_snapshot",
    "ambiguous",
    "invalid_relative_import",
]


class RevisionGraphError(ValueError):
    """Parsed evidence is missing or conflicts with its requested revision."""


@dataclass(frozen=True)
class ModuleNode:
    """One parsed module in a repository revision."""

    path: str
    module_name: str
    start_line: int
    end_line: int
    symbols: tuple[ParsedSymbol, ...]
    source_sha256: str
    test_calls: tuple[CallReference, ...] = ()
    imported_calls: tuple[CallReference, ...] = ()
    routes: tuple[RouteReference, ...] = ()
    attribute_references: tuple[AttributeReference, ...] = ()
    member_reads: tuple[MemberRead, ...] = ()


@dataclass(frozen=True)
class ImportEdge:
    """An import statement tied to its source path and line."""

    edge_type: Literal["imports"]
    source_path: str
    source_module: str
    source_line: int
    source_scope: str | None
    import_module: str | None
    relative_level: int
    requested_module: str
    target_path: str | None
    resolution_status: ResolutionStatus
    imported_names: tuple[tuple[str, str | None], ...]


@dataclass(frozen=True)
class FileNode:
    """Metadata for any allowlisted file included in a revision snapshot."""

    path: str
    size_bytes: int | None
    source_sha256: str


@dataclass(frozen=True)
class CodeGraph:
    """A graph whose nodes and edges belong to one repository revision."""

    repository_id: UUID
    commit_sha: str
    snapshot_sha256: str
    modules: tuple[ModuleNode, ...]
    import_edges: tuple[ImportEdge, ...]
    diagnostics: tuple[ParseDiagnostic, ...]
    documentation_references: tuple[DocumentationReference, ...] = ()
    file_manifest_complete: bool = False
    files: tuple[FileNode, ...] = ()


def _package_parts(module_name: str, path: str) -> list[str]:
    parts = module_name.split(".") if module_name else []
    if PurePosixPath(path).stem == "__init__":
        return parts
    return parts[:-1]


def _requested_module(
    source_module: str,
    source_path: str,
    import_ref: ImportReference,
    imported_name: str | None = None,
) -> tuple[str, bool]:
    if import_ref.module is None and import_ref.relative_level == 0:
        return imported_name or "", False

    if import_ref.relative_level == 0:
        return import_ref.module or "", False

    package = _package_parts(source_module, source_path)
    upward = import_ref.relative_level - 1
    if upward > len(package):
        return "", True
    if upward:
        package = package[:-upward]
    if import_ref.module:
        package.extend(import_ref.module.split("."))
    return ".".join(package), False


def _edges_for_import(
    source_path: str,
    source_module: str,
    import_ref: ImportReference,
    module_paths: dict[str, list[str]],
) -> list[ImportEdge]:
    candidates: list[tuple[str, tuple[tuple[str, str | None], ...]]] = []
    if import_ref.module is None and import_ref.relative_level == 0:
        for imported in import_ref.names:
            candidates.append((imported.name, ((imported.name, imported.alias),)))
    else:
        requested, invalid_relative = _requested_module(
            source_module,
            source_path,
            import_ref,
        )
        names = tuple((item.name, item.alias) for item in import_ref.names)
        if invalid_relative:
            return [
                ImportEdge(
                    edge_type="imports",
                    source_path=source_path,
                    source_module=source_module,
                    source_line=import_ref.line,
                    source_scope=import_ref.scope,
                    import_module=import_ref.module,
                    relative_level=import_ref.relative_level,
                    requested_module=requested,
                    target_path=None,
                    resolution_status="invalid_relative_import",
                    imported_names=names,
                )
            ]
        candidates.append((requested, names))

    edges: list[ImportEdge] = []
    for requested, names in candidates:
        local_paths = module_paths.get(requested, [])
        if len(local_paths) == 1:
            status: ResolutionStatus = "resolved"
            target = local_paths[0]
        elif len(local_paths) > 1:
            status = "ambiguous"
            target = None
        else:
            status = "not_in_snapshot"
            target = None
        edges.append(
            ImportEdge(
                edge_type="imports",
                source_path=source_path,
                source_module=source_module,
                source_line=import_ref.line,
                source_scope=import_ref.scope,
                import_module=import_ref.module,
                relative_level=import_ref.relative_level,
                requested_module=requested,
                target_path=target,
                resolution_status=status,
                imported_names=names,
            )
        )
    return edges


def build_import_graph(
    repository: Repository,
    revision: Revision,
    parsed_snapshot: ParsedSnapshot,
) -> CodeGraph:
    """Build local import edges only for a Git-revision-bound parse result.

    The function refuses unbound or cross-repository parse results. Use
    ``snapshot_git_revision`` before parsing so the bytes and paths are checked
    against the requested Git commit.
    """
    if revision.repository_id != repository.id:
        raise RevisionGraphError("revision belongs to a different repository")
    if parsed_snapshot.repository_id != repository.id:
        raise RevisionGraphError("parsed snapshot is not bound to this repository")
    if parsed_snapshot.revision_sha != revision.commit_sha:
        raise RevisionGraphError("parsed snapshot is not bound to this commit")
    if not parsed_snapshot.snapshot_sha256:
        raise RevisionGraphError("parsed snapshot is missing its content digest")

    modules = tuple(
        ModuleNode(
            path=module.path,
            module_name=module.module_name,
            start_line=module.start_line,
            end_line=module.end_line,
            symbols=module.symbols,
            source_sha256=module.source_sha256,
            test_calls=module.test_calls,
            imported_calls=module.imported_calls,
            routes=module.routes,
            attribute_references=module.attribute_references,
            member_reads=module.member_reads,
        )
        for module in parsed_snapshot.modules
    )
    module_paths: dict[str, list[str]] = {}
    # "src layout": when src/ is a plain directory (no src/__init__.py), code
    # under it is imported without the "src." prefix. Register that import name
    # too; the path-derived name keeps resolving, and collisions stay ambiguous.
    src_is_layout_root = not any(module.path == "src/__init__.py" for module in modules)
    for module in modules:
        names = {module.module_name}
        if (
            src_is_layout_root
            and module.path.startswith("src/")
            and module.module_name.startswith("src.")
        ):
            names.add(module.module_name.removeprefix("src."))
        for name in sorted(names):
            module_paths.setdefault(name, []).append(module.path)
    for paths in module_paths.values():
        paths.sort()

    edges: list[ImportEdge] = []
    parsed_by_path = {module.path: module for module in parsed_snapshot.modules}
    for module in parsed_snapshot.modules:
        for import_ref in module.imports:
            edges.extend(
                _edges_for_import(
                    module.path,
                    module.module_name,
                    import_ref,
                    module_paths,
                )
            )
    edges.sort(
        key=lambda edge: (
            edge.source_path,
            edge.source_line,
            edge.requested_module,
            edge.source_scope or "",
        )
    )
    # parsed_by_path construction also asserts there is one parsed module per path.
    if len(parsed_by_path) != len(parsed_snapshot.modules):
        raise RevisionGraphError("parsed snapshot contains duplicate module paths")

    return CodeGraph(
        repository_id=repository.id,
        commit_sha=revision.commit_sha,
        snapshot_sha256=parsed_snapshot.snapshot_sha256,
        modules=modules,
        import_edges=tuple(edges),
        diagnostics=parsed_snapshot.diagnostics,
        documentation_references=parsed_snapshot.documentation_references,
        file_manifest_complete=parsed_snapshot.file_manifest_complete,
        files=tuple(
            FileNode(item.path, item.size_bytes, item.sha256)
            for item in parsed_snapshot.files
        ),
    )
