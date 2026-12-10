"""Revision-scoped code graph construction."""

from engineering_intelligence.graph.impact import (
    ChangeImpactReport,
    ImpactAnalysisError,
    ImportImpact,
    ModuleChange,
    SymbolChange,
    TestImpactCandidate,
    SymbolTestImpactCandidate,
    TestCallImpactCandidate,
    OneHopTestCallPathCandidate,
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
    "ChangeImpactReport",
    "ImpactAnalysisError",
    "ImportImpact",
    "ModuleChange",
    "SymbolChange",
    "TestImpactCandidate",
    "SymbolTestImpactCandidate",
    "TestCallImpactCandidate",
    "OneHopTestCallPathCandidate",
    "compare_graphs",
    "CodeGraph",
    "ImportEdge",
    "ModuleNode",
    "RevisionGraphError",
    "build_import_graph",
]
