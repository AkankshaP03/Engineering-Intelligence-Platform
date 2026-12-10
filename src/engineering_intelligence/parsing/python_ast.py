"""Extract Python module, symbol, import, and source-range facts with ``ast``."""

import ast
import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID

from engineering_intelligence.ingestion.snapshot import RepositorySnapshot


@dataclass(frozen=True)
class ParsedSymbol:
    """A class or function declaration with a qualified name and line range."""

    kind: Literal["class", "function"]
    name: str
    qualified_name: str
    start_line: int
    end_line: int
    is_async: bool = False
    ast_sha256: str = ""


@dataclass(frozen=True)
class ImportedName:
    """One imported name and its optional alias."""

    name: str
    alias: str | None


@dataclass(frozen=True)
class ImportReference:
    """An import statement, including its relative level and lexical scope."""

    module: str | None
    names: tuple[ImportedName, ...]
    relative_level: int
    line: int
    scope: str | None


@dataclass(frozen=True)
class ParseDiagnostic:
    """A syntax/encoding failure for one file; no source text is retained."""

    path: str
    line: int | None
    column: int | None
    message: str


@dataclass(frozen=True)
class ParsedModule:
    """Structural facts extracted from one Python source file."""

    path: str
    module_name: str
    start_line: int
    end_line: int
    symbols: tuple[ParsedSymbol, ...]
    imports: tuple[ImportReference, ...]
    source_sha256: str


@dataclass(frozen=True)
class ParsedSnapshot:
    """Successful module parses and independent per-file diagnostics."""

    modules: tuple[ParsedModule, ...]
    diagnostics: tuple[ParseDiagnostic, ...]
    snapshot_sha256: str
    repository_id: UUID | None
    revision_sha: str | None


def _module_name(path: str) -> str:
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _start_line(node: ast.AST) -> int:
    line = getattr(node, "lineno", 1)
    decorators = getattr(node, "decorator_list", ())
    if decorators:
        line = min(line, *(decorator.lineno for decorator in decorators))
    return line


def _end_line(node: ast.AST) -> int:
    return getattr(node, "end_lineno", None) or getattr(node, "lineno", 1)


class _PythonFactsVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.symbols: list[ParsedSymbol] = []
        self.imports: list[ImportReference] = []
        self.scope: list[str] = []

    def _qualified_name(self, name: str) -> str:
        return ".".join((*self.scope, name))

    def _add_symbol(
        self,
        node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
        *,
        kind: Literal["class", "function"],
        is_async: bool = False,
    ) -> None:
        self.symbols.append(
            ParsedSymbol(
                kind=kind,
                name=node.name,
                qualified_name=self._qualified_name(node.name),
                start_line=_start_line(node),
                end_line=_end_line(node),
                is_async=is_async,
                ast_sha256=hashlib.sha256(
                    ast.dump(node, include_attributes=False).encode("utf-8")
                ).hexdigest(),
            )
        )

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._add_symbol(node, kind="class")
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._add_symbol(node, kind="function")
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._add_symbol(node, kind="function", is_async=True)
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_Import(self, node: ast.Import) -> None:
        self.imports.append(
            ImportReference(
                module=None,
                names=tuple(ImportedName(item.name, item.asname) for item in node.names),
                relative_level=0,
                line=node.lineno,
                scope=".".join(self.scope) or None,
            )
        )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.imports.append(
            ImportReference(
                module=node.module,
                names=tuple(ImportedName(item.name, item.asname) for item in node.names),
                relative_level=node.level,
                line=node.lineno,
                scope=".".join(self.scope) or None,
            )
        )


def _parse_module(path: str, content: bytes) -> tuple[ParsedModule | None, ParseDiagnostic | None]:
    try:
        tree = ast.parse(content, filename=path, mode="exec", type_comments=True)
    except SyntaxError as error:
        return None, ParseDiagnostic(
            path=path,
            line=error.lineno,
            column=error.offset,
            message=error.msg,
        )
    except UnicodeError:
        return None, ParseDiagnostic(
            path=path,
            line=None,
            column=None,
            message="source encoding could not be decoded",
        )

    visitor = _PythonFactsVisitor()
    visitor.visit(tree)
    visitor.symbols.sort(key=lambda item: (item.start_line, item.end_line, item.qualified_name))
    visitor.imports.sort(key=lambda item: (item.line, item.scope or ""))
    line_count = max(1, len(content.splitlines()))
    return (
        ParsedModule(
            path=path,
            module_name=_module_name(path),
            start_line=1,
            end_line=line_count,
            symbols=tuple(visitor.symbols),
            imports=tuple(visitor.imports),
            source_sha256=hashlib.sha256(content).hexdigest(),
        ),
        None,
    )


def parse_snapshot(snapshot: RepositorySnapshot) -> ParsedSnapshot:
    """Parse Python files in ``snapshot`` while isolating per-file failures."""
    modules: list[ParsedModule] = []
    diagnostics: list[ParseDiagnostic] = []

    for file in snapshot.files:
        if PurePosixPath(file.path).suffix.lower() not in {".py", ".pyi"}:
            continue
        module, diagnostic = _parse_module(file.path, file.content)
        if diagnostic is not None:
            diagnostics.append(diagnostic)
        elif module is not None:
            modules.append(module)

    modules.sort(key=lambda item: item.path)
    diagnostics.sort(key=lambda item: (item.path, item.line or 0, item.column or 0))
    return ParsedSnapshot(
        modules=tuple(modules),
        diagnostics=tuple(diagnostics),
        snapshot_sha256=snapshot.sha256,
        repository_id=snapshot.repository_id,
        revision_sha=snapshot.revision_sha,
    )
