"""Syntax-aware source parsing for repository snapshots."""

from engineering_intelligence.parsing.python_ast import (
    AttributeReference,
    CallReference,
    DocumentationReference,
    ImportReference,
    ImportedName,
    MemberRead,
    ParseDiagnostic,
    ParsedModule,
    ParsedFileRecord,
    ParsedSnapshot,
    ParsedSymbol,
    RouteReference,
    parse_snapshot,
)

__all__ = [
    "AttributeReference",
    "CallReference",
    "DocumentationReference",
    "ImportReference",
    "ImportedName",
    "MemberRead",
    "ParseDiagnostic",
    "ParsedModule",
    "ParsedFileRecord",
    "ParsedSnapshot",
    "ParsedSymbol",
    "RouteReference",
    "parse_snapshot",
]
