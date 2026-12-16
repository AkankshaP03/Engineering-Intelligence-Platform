"""Pydantic request and response contracts."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RepositoryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=200)]


class RepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    created_at: datetime


class RevisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commit_sha: Annotated[
        str,
        Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$"),
    ]


class RevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    repository_id: UUID
    commit_sha: str
    created_at: datetime


class GraphAnalysisResponse(BaseModel):
    """Bounded summary of a graph built for one authorized revision."""

    repository_id: UUID
    commit_sha: str
    snapshot_sha256: str
    module_count: int
    symbol_count: int
    import_edge_count: int
    import_resolution_counts: dict[str, int]
    diagnostic_count: int


class ChangeImpactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_commit_sha: Annotated[
        str,
        Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$"),
    ]
    head_commit_sha: Annotated[
        str,
        Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$"),
    ]


class ModuleChangeResponse(BaseModel):
    path: str
    change: Literal["added", "removed", "modified"]
    base_sha256: str | None
    head_sha256: str | None


class FileChangeResponse(BaseModel):
    base_path: str | None
    head_path: str | None
    change: Literal["added", "removed", "modified", "renamed"]
    base_sha256: str | None
    head_sha256: str | None
    base_size_bytes: int | None
    head_size_bytes: int | None


class SymbolChangeResponse(BaseModel):
    path: str
    module_name: str
    qualified_name: str
    kind: Literal["class", "function"]
    change: Literal["added", "removed", "modified"]
    base_lines: tuple[int, int] | None
    head_lines: tuple[int, int] | None
    base_ast_sha256: str | None
    head_ast_sha256: str | None


class ImportImpactResponse(BaseModel):
    revision_side: Literal["base", "head"]
    importer_path: str
    importer_line: int
    changed_module_path: str
    requested_module: str


class TestImpactResponse(BaseModel):
    test_path: str
    changed_module_path: str
    base_import_lines: list[int]
    head_import_lines: list[int]
    evidence_scope: Literal["direct_static_test_import"] = "direct_static_test_import"


class SymbolTestImpactResponse(BaseModel):
    test_path: str
    changed_module_path: str
    changed_symbol: str
    base_import_lines: list[int]
    head_import_lines: list[int]
    evidence_scope: Literal["direct_static_symbol_test_import"] = (
        "direct_static_symbol_test_import"
    )


class ReexportTestImpactResponse(BaseModel):
    test_path: str
    export_module_path: str
    exported_name: str
    changed_module_path: str
    changed_symbol: str
    base_reference_lines: list[int]
    head_reference_lines: list[int]
    evidence_scope: Literal["static_package_export_resolution"] = (
        "static_package_export_resolution"
    )


class MethodTestImpactResponse(BaseModel):
    test_path: str
    changed_module_path: str
    changed_class: str
    changed_method: str
    reached_class_path: str
    reached_class: str
    base_member_lines: list[int]
    head_member_lines: list[int]
    evidence_scope: Literal["static_member_name_and_class_reach"] = (
        "static_member_name_and_class_reach"
    )


class TestCallImpactResponse(BaseModel):
    test_path: str
    changed_module_path: str
    changed_symbol: str
    base_import_lines: list[int]
    head_import_lines: list[int]
    base_call_lines: list[int]
    head_call_lines: list[int]
    evidence_scope: Literal["direct_static_test_call"] = "direct_static_test_call"


class TestCallPathImpactResponse(BaseModel):
    test_path: str
    intermediate_module_path: str
    intermediate_symbol: str
    changed_module_path: str
    changed_symbol: str
    base_test_import_lines: list[int]
    head_test_import_lines: list[int]
    base_test_call_lines: list[int]
    head_test_call_lines: list[int]
    base_intermediate_import_lines: list[int]
    head_intermediate_import_lines: list[int]
    base_intermediate_call_lines: list[int]
    head_intermediate_call_lines: list[int]
    evidence_scope: Literal["one_hop_static_test_call_path"] = (
        "one_hop_static_test_call_path"
    )


class TestCallTwoHopImpactResponse(BaseModel):
    test_path: str
    first_intermediate_module_path: str
    first_intermediate_symbol: str
    second_intermediate_module_path: str
    second_intermediate_symbol: str
    changed_module_path: str
    changed_symbol: str
    base_test_import_lines: list[int]
    head_test_import_lines: list[int]
    base_test_call_lines: list[int]
    head_test_call_lines: list[int]
    base_first_intermediate_import_lines: list[int]
    head_first_intermediate_import_lines: list[int]
    base_first_intermediate_call_lines: list[int]
    head_first_intermediate_call_lines: list[int]
    base_second_intermediate_import_lines: list[int]
    head_second_intermediate_import_lines: list[int]
    base_second_intermediate_call_lines: list[int]
    head_second_intermediate_call_lines: list[int]
    evidence_scope: Literal["two_hop_static_test_call_path"] = (
        "two_hop_static_test_call_path"
    )


class ApiImpactResponse(BaseModel):
    method: str
    route_path: str
    handler_path: str
    handler_symbol: str
    base_route_lines: list[int]
    head_route_lines: list[int]
    base_handler_lines: list[int]
    head_handler_lines: list[int]
    evidence_scope: Literal["static_route_decorator_handler"] = (
        "static_route_decorator_handler"
    )


class DocumentationImpactResponse(BaseModel):
    documentation_path: str
    changed_module_path: str
    changed_symbol: str
    base_reference_lines: list[int]
    head_reference_lines: list[int]
    evidence_scope: Literal["explicit_doc_code_span_reference"] = (
        "explicit_doc_code_span_reference"
    )


class ChangeImpactResponse(BaseModel):
    repository_id: UUID
    base_commit_sha: str
    head_commit_sha: str
    base_snapshot_sha256: str
    head_snapshot_sha256: str
    evidence_scope: Literal["static_graph_evidence"] = "static_graph_evidence"
    changed_file_count: int
    changed_module_count: int
    changed_symbol_count: int
    import_impact_count: int
    test_candidate_count: int
    symbol_test_candidate_count: int
    test_call_candidate_count: int
    test_call_path_candidate_count: int
    test_call_two_hop_candidate_count: int
    api_candidate_count: int
    documentation_candidate_count: int
    reexport_test_candidate_count: int
    method_test_candidate_count: int
    changed_files: list[FileChangeResponse]
    changed_modules: list[ModuleChangeResponse]
    changed_symbols: list[SymbolChangeResponse]
    import_impacts: list[ImportImpactResponse]
    test_candidates: list[TestImpactResponse]
    symbol_test_candidates: list[SymbolTestImpactResponse]
    test_call_candidates: list[TestCallImpactResponse]
    test_call_path_candidates: list[TestCallPathImpactResponse]
    test_call_two_hop_candidates: list[TestCallTwoHopImpactResponse]
    api_candidates: list[ApiImpactResponse]
    documentation_candidates: list[DocumentationImpactResponse]
    reexport_test_candidates: list[ReexportTestImpactResponse]
    method_test_candidates: list[MethodTestImpactResponse]
    truncated: bool
