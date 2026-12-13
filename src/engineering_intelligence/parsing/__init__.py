"""Syntax-aware source parsing for repository snapshots."""

from engineering_intelligence.parsing.python_ast import (
    CallReference,
    DocumentationReference,
    ImportReference,
    ImportedName,
    ParseDiagnostic,
    ParsedModule,
    ParsedFileRecord,
    ParsedSnapshot,
    ParsedSymbol,
    RouteReference,
    parse_snapshot,
)

__all__ = [
    "CallReference",
    "DocumentationReference",
    "ImportReference",
    "ImportedName",
    "ParseDiagnostic",
    "ParsedModule",
    "ParsedFileRecord",
    "ParsedSnapshot",
    "ParsedSymbol",
    "RouteReference",
    "parse_snapshot",
]
