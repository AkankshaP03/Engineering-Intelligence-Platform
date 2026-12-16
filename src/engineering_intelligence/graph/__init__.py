"""Revision-scoped code graph construction."""

from engineering_intelligence.graph.impact import (
    ApiImpactCandidate,
    ChangeImpactReport,
    DocumentationImpactCandidate,
    FileChange,
    ImpactAnalysisError,
    ImportImpact,
    ModuleChange,
    SymbolChange,
    TestImpactCandidate,
    SymbolTestImpactCandidate,
    TestCallImpactCandidate,
    OneHopTestCallPathCandidate,
    ReexportTestImpactCandidate,
    MethodTestImpactCandidate,
    compare_graphs,
)
from engineering_intelligence.graph.imports import (
    CodeGraph,
    ImportEdge,
    ModuleNode,
    RevisionGraphError,
    build_import_graph,
)

__all__ = [
    "ApiImpactCandidate",
    "ChangeImpactReport",
    "DocumentationImpactCandidate",
    "FileChange",
    "ImpactAnalysisError",
    "ImportImpact",
    "ModuleChange",
    "SymbolChange",
    "TestImpactCandidate",
    "SymbolTestImpactCandidate",
    "TestCallImpactCandidate",
    "OneHopTestCallPathCandidate",
    "ReexportTestImpactCandidate",
    "MethodTestImpactCandidate",
    "compare_graphs",
    "CodeGraph",
    "ImportEdge",
    "ModuleNode",
    "RevisionGraphError",
    "build_import_graph",
]
