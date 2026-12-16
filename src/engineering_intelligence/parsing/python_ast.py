"""Extract Python module, symbol, import, and source-range facts with ``ast``."""

import ast
import hashlib
import re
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
    # Dotted base-class expressions (``Base``, ``pkg.Base``) for classes;
    # other base expressions (calls, subscripts) are omitted.
    bases: tuple[str, ...] = ()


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
class CallReference:
    """A direct name call with its enclosing function scope."""

    called_name: str
    line: int
    scope: str
    is_shadowed: bool = False


@dataclass(frozen=True)
class AttributeReference:
    """A ``name.attribute`` read in a test module where ``name`` is an import binding.

    Lets impact analysis follow ``import pkg`` + ``pkg.Thing`` to the module
    that declares ``Thing``. Recorded once per (name, attribute, scope) with
    the first line it appears on.
    """

    base_name: str
    attribute: str
    line: int
    scope: str | None


@dataclass(frozen=True)
class MemberRead:
    """An attribute name read on any object in a test module (``client.options``).

    Recorded once per attribute name with its first line. Receivers are not
    typed, so this is only meaningful combined with evidence that the test
    reaches the class that defines the member.
    """

    attribute: str
    line: int


@dataclass(frozen=True)
class RouteReference:
    """A literal FastAPI/Starlette route decorator tied to its handler."""

    method: str
    path: str
    handler: str
    line: int


@dataclass(frozen=True)
class DocumentationReference:
    """A qualified code identifier explicitly mentioned in Markdown/RST."""

    path: str
    symbol_name: str
    line: int


@dataclass(frozen=True)
class ParseDiagnostic:
    """A syntax/encoding failure for one file; no source text is retained."""

    path: str
    line: int | None
    column: int | None
    message: str


@dataclass(frozen=True)
class ParsedFileRecord:
    """Path and content identity for an included file; never stores its bytes."""

    path: str
    size_bytes: int
    sha256: str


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
    test_calls: tuple[CallReference, ...] = ()
    imported_calls: tuple[CallReference, ...] = ()
    routes: tuple[RouteReference, ...] = ()
    attribute_references: tuple[AttributeReference, ...] = ()
    member_reads: tuple[MemberRead, ...] = ()


@dataclass(frozen=True)
class ParsedSnapshot:
    """Successful module parses and independent per-file diagnostics."""

    modules: tuple[ParsedModule, ...]
    diagnostics: tuple[ParseDiagnostic, ...]
    snapshot_sha256: str
    repository_id: UUID | None
    revision_sha: str | None
    documentation_references: tuple[DocumentationReference, ...] = ()
    file_manifest_complete: bool = False
    files: tuple[ParsedFileRecord, ...] = ()


def is_test_module(path: str) -> bool:
    """Return whether ``path`` follows a common Python test-file convention."""
    source_path = PurePosixPath(path)
    if source_path.suffix.lower() != ".py":
        return False
    return (
        any(part.lower() in {"test", "tests"} for part in source_path.parts[:-1])
        or source_path.name.startswith("test_")
        or source_path.name.endswith("_test.py")
    )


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


def _dotted_name(node: ast.expr) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


class _PythonFactsVisitor(ast.NodeVisitor):
    def __init__(self, *, collect_test_calls: bool) -> None:
        self.symbols: list[ParsedSymbol] = []
        self.imports: list[ImportReference] = []
        self.routes: list[RouteReference] = []
        self.test_calls: list[CallReference] = []
        self.name_calls: list[CallReference] = []
        self.attribute_reads: list[AttributeReference] = []
        self.member_reads: dict[str, int] = {}
        self.collect_test_calls = collect_test_calls
        self.scope: list[str] = []

    def _qualified_name(self, name: str) -> str:
        return ".".join((*self.scope, name))

    @staticmethod
    def _literal_route(decorator: ast.expr, handler: str) -> list[RouteReference]:
        if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
            return []
        route_kind = decorator.func.attr.lower()
        methods_by_kind = {
            "get": ("GET",),
            "post": ("POST",),
            "put": ("PUT",),
            "patch": ("PATCH",),
            "delete": ("DELETE",),
            "options": ("OPTIONS",),
            "head": ("HEAD",),
            "api_route": ("GET",),
            "route": ("GET",),
        }
        if route_kind not in methods_by_kind:
            return []
        path_node = decorator.args[0] if decorator.args else next(
            (item.value for item in decorator.keywords if item.arg == "path"), None
        )
        if not isinstance(path_node, ast.Constant) or not isinstance(path_node.value, str):
            return []
        methods_node = next(
            (item.value for item in decorator.keywords if item.arg == "methods"), None
        )
        methods = methods_by_kind[route_kind]
        if methods_node is not None:
            if not isinstance(methods_node, (ast.List, ast.Tuple)) or not all(
                isinstance(item, ast.Constant) and isinstance(item.value, str)
                for item in methods_node.elts
            ):
                return []
            methods = tuple(sorted({item.value.upper() for item in methods_node.elts}))
        return [
            RouteReference(method, path_node.value, handler, decorator.lineno)
            for method in methods
        ]

    def _add_symbol(
        self,
        node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
        *,
        kind: Literal["class", "function"],
        is_async: bool = False,
    ) -> None:
        qualified_name = self._qualified_name(node.name)
        bases = tuple(
            name
            for name in (_dotted_name(base) for base in getattr(node, "bases", ()))
            if name is not None
        )
        for decorator in node.decorator_list:
            self.routes.extend(self._literal_route(decorator, qualified_name))
        self.symbols.append(
            ParsedSymbol(
                kind=kind,
                name=node.name,
                qualified_name=qualified_name,
                start_line=_start_line(node),
                end_line=_end_line(node),
                is_async=is_async,
                bases=bases,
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

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if self.collect_test_calls and isinstance(node.ctx, ast.Load):
            line = self.member_reads.get(node.attr)
            if line is None or node.lineno < line:
                self.member_reads[node.attr] = node.lineno
        if (
            self.collect_test_calls
            and isinstance(node.value, ast.Name)
            and isinstance(node.ctx, ast.Load)
        ):
            self.attribute_reads.append(
                AttributeReference(
                    base_name=node.value.id,
                    attribute=node.attr,
                    line=node.lineno,
                    scope=".".join(self.scope) or None,
                )
            )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if self.scope and isinstance(node.func, ast.Name):
            reference = CallReference(
                called_name=node.func.id,
                line=node.lineno,
                scope=".".join(self.scope),
            )
            self.name_calls.append(reference)
            if self.collect_test_calls and self.scope[-1].startswith("test"):
                self.test_calls.append(reference)
        self.generic_visit(node)


class _FunctionBindingsVisitor(ast.NodeVisitor):
    """Collect conservative local bindings per function scope."""

    def __init__(self) -> None:
        self.scope_parts: list[str] = []
        self.function_scopes: list[str] = []
        self.bindings: dict[str, set[str]] = {}

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if self.function_scopes:
            self.bindings[self.function_scopes[-1]].add(node.name)
        self.scope_parts.append(node.name)
        previous_functions = self.function_scopes
        self.function_scopes = []
        self.generic_visit(node)
        self.function_scopes = previous_functions
        self.scope_parts.pop()

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if self.function_scopes:
            self.bindings[self.function_scopes[-1]].add(node.name)
        self.scope_parts.append(node.name)
        scope = ".".join(self.scope_parts)
        self.function_scopes.append(scope)
        local_names = self.bindings.setdefault(scope, set())
        arguments = node.args
        local_names.update(
            argument.arg
            for argument in (
                *arguments.posonlyargs,
                *arguments.args,
                *arguments.kwonlyargs,
            )
        )
        if arguments.vararg is not None:
            local_names.add(arguments.vararg.arg)
        if arguments.kwarg is not None:
            local_names.add(arguments.kwarg.arg)
        for statement in node.body:
            self.visit(statement)
        self.function_scopes.pop()
        self.scope_parts.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Name(self, node: ast.Name) -> None:
        if self.function_scopes and isinstance(node.ctx, ast.Store):
            self.bindings[self.function_scopes[-1]].add(node.id)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        # Lambda parameters and bodies have their own lexical scope. The call
        # matcher does not resolve that scope, so do not fold it into a parent.
        return


def _enclosing_scopes(scope: str | None) -> tuple[str, ...]:
    if not scope:
        return ()
    parts = scope.split(".")
    return tuple(".".join(parts[:end]) for end in range(len(parts), 0, -1))


def _parse_module(path: str, content: bytes) -> tuple[ParsedModule | None, ParseDiagnostic | None]:
    try:
        tree = ast.parse(content, filename=path, mode="exec", type_comments=True)
    except RecursionError:
        return None, ParseDiagnostic(
            path=path,
            line=None,
            column=None,
            message="source nesting exceeds the parser's analysis limit",
        )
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

    visitor = _PythonFactsVisitor(collect_test_calls=is_test_module(path))
    binding_visitor = _FunctionBindingsVisitor()
    try:
        visitor.visit(tree)
        binding_visitor.visit(tree)
    except RecursionError:
        # Recursive AST traversal and ``ast.dump`` fingerprints exceed the
        # interpreter stack on deeply nested expressions. Isolate the file as
        # a diagnostic so one input cannot abort analysis of the snapshot.
        return None, ParseDiagnostic(
            path=path,
            line=None,
            column=None,
            message="source nesting exceeds the parser's analysis limit",
        )

    def annotate_shadowing(call: CallReference) -> CallReference:
        return CallReference(
            called_name=call.called_name,
            line=call.line,
            scope=call.scope,
            is_shadowed=call.called_name
            in binding_visitor.bindings.get(call.scope, set()),
        )

    visitor.symbols.sort(key=lambda item: (item.start_line, item.end_line, item.qualified_name))
    visitor.imports.sort(key=lambda item: (item.line, item.scope or ""))
    test_calls = tuple(
        annotate_shadowing(call)
        for call in sorted(
            visitor.test_calls,
            key=lambda item: (item.line, item.scope, item.called_name),
        )
    )
    imported_bindings = {
        (item.alias or item.name, import_ref.scope)
        for import_ref in visitor.imports
        for item in import_ref.names
    }
    imported_calls = tuple(
        annotate_shadowing(call)
        for call in sorted(
            (
                call
                for call in visitor.name_calls
                if (call.called_name, None) in imported_bindings
                or (call.called_name, call.scope) in imported_bindings
            ),
            key=lambda item: (item.line, item.scope, item.called_name),
        )
    )
    # Keep reads whose base is an import binding visible in that scope; local
    # variables (``client.get``) are not module references.
    # ``import a.b`` binds ``a``; an alias binds the alias.
    module_bindings = {
        (item.alias or item.name.split(".")[0], import_ref.scope)
        for import_ref in visitor.imports
        for item in import_ref.names
    }
    first_reads: dict[tuple[str, str, str | None], AttributeReference] = {}
    for read in sorted(visitor.attribute_reads, key=lambda item: (item.line, item.scope or "")):
        if (read.base_name, None) not in module_bindings and not any(
            (read.base_name, scope) in module_bindings
            for scope in _enclosing_scopes(read.scope)
        ):
            continue
        first_reads.setdefault((read.base_name, read.attribute, read.scope), read)
    attribute_references = tuple(
        sorted(
            first_reads.values(),
            key=lambda item: (item.line, item.scope or "", item.base_name, item.attribute),
        )
    )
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
            test_calls=test_calls,
            imported_calls=imported_calls,
            routes=tuple(sorted(visitor.routes, key=lambda item: (item.line, item.method, item.path))),
            attribute_references=attribute_references,
            member_reads=tuple(
                MemberRead(attribute, line)
                for attribute, line in sorted(visitor.member_reads.items(), key=lambda item: (item[1], item[0]))
            ),
        ),
        None,
    )


_DOC_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_DOC_QUALIFIED_NAME = re.compile(r"(?:[A-Za-z_]\w*\.)*[A-Za-z_]\w*\Z")


def _parse_documentation_references(
    path: str, content: bytes
) -> tuple[tuple[DocumentationReference, ...], ParseDiagnostic | None]:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return (), ParseDiagnostic(
            path=path,
            line=None,
            column=None,
            message="documentation encoding could not be decoded as UTF-8",
        )
    references: list[DocumentationReference] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for match in _DOC_INLINE_CODE.finditer(line):
            symbol_name = match.group(1).strip()
            if _DOC_QUALIFIED_NAME.fullmatch(symbol_name):
                references.append(
                    DocumentationReference(path, symbol_name, line_number)
                )
    return tuple(references), None


def parse_snapshot(snapshot: RepositorySnapshot) -> ParsedSnapshot:
    """Parse Python files in ``snapshot`` while isolating per-file failures."""
    modules: list[ParsedModule] = []
    diagnostics: list[ParseDiagnostic] = []
    documentation_references: list[DocumentationReference] = []
    files = tuple(
        ParsedFileRecord(path=item.path, size_bytes=item.size_bytes, sha256=item.sha256)
        for item in snapshot.files
    )

    for file in snapshot.files:
        suffix = PurePosixPath(file.path).suffix.lower()
        if suffix in {".md", ".rst"}:
            references, diagnostic = _parse_documentation_references(
                file.path, file.content
            )
            documentation_references.extend(references)
            if diagnostic is not None:
                diagnostics.append(diagnostic)
            continue
        if suffix not in {".py", ".pyi"}:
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
        documentation_references=tuple(
            sorted(
                documentation_references,
                key=lambda item: (item.path, item.line, item.symbol_name),
            )
        ),
        file_manifest_complete=True,
        files=files,
    )
