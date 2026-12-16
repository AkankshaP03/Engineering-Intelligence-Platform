"""Turn a ChangeGuard impact report into reviewable test cases.

Each test case points a reviewer at one thing to verify: a test file to run,
an API route to exercise, a document to re-read, or a changed declaration with
no static test evidence. Cases are ordered deterministically so re-running the
same pull request produces the same document.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from engineering_intelligence.graph.impact import ChangeImpactReport
from engineering_intelligence.parsing.python_ast import is_test_module


CaseArea = Literal["test", "broad_impact", "api", "documentation", "coverage_gap"]

# Strongest first. The label is shown to reviewers; it names the static rule,
# never a claim about execution or coverage.
SIGNAL_LABELS = {
    "direct_call": "test calls changed function",
    "one_hop": "test reaches change through 1 function",
    "two_hop": "test reaches change through 2 functions",
    "method_use": "test uses changed method of a class it reaches",
    "symbol_import": "test imports changed declaration",
    "reexport": "test uses changed declaration via package export",
    "module_import": "test imports changed module",
}
_SIGNAL_ORDER = tuple(SIGNAL_LABELS)
_MAX_EVIDENCE_PER_CASE = 6
# A changed declaration or method that package exports or method-name reads
# connect to more test files than this is a hub (``flask.Flask``,
# ``App.route``). Listing every test file is not useful review advice; one
# "run the full suite" case replaces them. Only these two wide signals are
# collapsed: direct, call-path, and import evidence still produce per-file cases.
BROAD_IMPACT_TEST_FILES = 10


@dataclass(frozen=True)
class EvidenceLine:
    """One line-addressable fact supporting a test case."""

    signal: str
    location: str
    detail: str


@dataclass(frozen=True)
class ReviewTestCase:
    """A single verification a reviewer should perform for the change."""

    case_id: str
    area: CaseArea
    target: str
    strongest_signal: str
    suggested_check: str
    evidence: tuple[EvidenceLine, ...]
    status: str = "Not run"


def _first_line(head: tuple[int, ...], base: tuple[int, ...]) -> tuple[str, int | None]:
    if head:
        return "head", head[0]
    if base:
        return "base", base[0]
    return "head", None


def _location(path: str, head: tuple[int, ...], base: tuple[int, ...]) -> str:
    side, line = _first_line(head, base)
    if line is None:
        return path
    suffix = "" if side == "head" else " (base)"
    return f"{path}:{line}{suffix}"


def _wide_evidence(report: ChangeImpactReport) -> list[tuple[tuple[str, str], str, str, EvidenceLine]]:
    """Export and method-use evidence as ``(changed key, test path, signal, line)``."""
    entries = []
    for item in report.reexport_test_candidates:
        entries.append((
            (item.changed_module_path, item.changed_symbol),
            item.test_path,
            "reexport",
            EvidenceLine(
                SIGNAL_LABELS["reexport"],
                _location(item.test_path, item.head_reference_lines, item.base_reference_lines),
                f"`{item.exported_name}` from `{item.export_module_path}` is "
                f"`{item.changed_symbol}` in `{item.changed_module_path}`",
            ),
        ))
    for item in report.method_test_candidates:
        via = (
            f" via subclass `{item.reached_class}`"
            if (item.reached_class_path, item.reached_class) != (item.changed_module_path, item.changed_class)
            else ""
        )
        entries.append((
            (item.changed_module_path, f"{item.changed_class}.{item.changed_method}"),
            item.test_path,
            "method_use",
            EvidenceLine(
                SIGNAL_LABELS["method_use"],
                _location(item.test_path, item.head_member_lines, item.base_member_lines),
                f"reads `.{item.changed_method}`; `{item.changed_class}` in "
                f"`{item.changed_module_path}`{via}",
            ),
        ))
    return entries


def _broad_reach(report: ChangeImpactReport) -> dict[tuple[str, str], set[str]]:
    reach: dict[tuple[str, str], set[str]] = {}
    for key, test_path, _signal, _line in _wide_evidence(report):
        reach.setdefault(key, set()).add(test_path)
    return {key: tests for key, tests in reach.items() if len(tests) > BROAD_IMPACT_TEST_FILES}


def _test_cases(report: ChangeImpactReport) -> list[tuple[str, CaseArea, str, str, str, list[EvidenceLine]]]:
    by_test: dict[str, list[tuple[int, EvidenceLine]]] = {}
    broad = _broad_reach(report)

    def add(signal: str, test_path: str, evidence: EvidenceLine) -> None:
        by_test.setdefault(test_path, []).append((_SIGNAL_ORDER.index(signal), evidence))

    for item in report.test_call_candidates:
        add("direct_call", item.test_path, EvidenceLine(
            SIGNAL_LABELS["direct_call"],
            _location(item.test_path, item.head_call_lines, item.base_call_lines),
            f"calls `{item.changed_symbol}` from `{item.changed_module_path}`",
        ))
    for item in report.test_call_path_candidates:
        add("one_hop", item.test_path, EvidenceLine(
            SIGNAL_LABELS["one_hop"],
            _location(item.test_path, item.head_test_call_lines, item.base_test_call_lines),
            f"`{item.intermediate_symbol}` → `{item.changed_symbol}` in `{item.changed_module_path}`",
        ))
    for item in report.test_call_two_hop_candidates:
        add("two_hop", item.test_path, EvidenceLine(
            SIGNAL_LABELS["two_hop"],
            _location(item.test_path, item.head_test_call_lines, item.base_test_call_lines),
            f"`{item.first_intermediate_symbol}` → `{item.second_intermediate_symbol}` → "
            f"`{item.changed_symbol}` in `{item.changed_module_path}`",
        ))
    for item in report.symbol_test_candidates:
        add("symbol_import", item.test_path, EvidenceLine(
            SIGNAL_LABELS["symbol_import"],
            _location(item.test_path, item.head_import_lines, item.base_import_lines),
            f"imports `{item.changed_symbol}` from `{item.changed_module_path}`",
        ))
    for key, test_path, signal, line in _wide_evidence(report):
        if key not in broad:
            add(signal, test_path, line)
    for item in report.test_candidates:
        add("module_import", item.test_path, EvidenceLine(
            SIGNAL_LABELS["module_import"],
            _location(item.test_path, item.head_import_lines, item.base_import_lines),
            f"imports changed module `{item.changed_module_path}`",
        ))

    cases = []
    for test_path, items in sorted(by_test.items(), key=lambda entry: (min(rank for rank, _ in entry[1]), entry[0])):
        ordered = sorted(set(items), key=lambda pair: (pair[0], pair[1].location, pair[1].detail))
        evidence = [line for _rank, line in ordered[:_MAX_EVIDENCE_PER_CASE]]
        cases.append((
            f"test::{test_path}",
            "test",
            test_path,
            evidence[0].signal,
            f"Run `pytest {test_path}` and confirm assertions cover the changed behavior",
            evidence,
        ))
    return cases


def _broad_impact_cases(report: ChangeImpactReport):
    broad = _broad_reach(report)
    entries = _wide_evidence(report)
    cases = []
    for key in sorted(broad):
        changed_path, symbol = key
        count = len(broad[key])
        samples = sorted(
            {(test_path, line) for entry_key, test_path, _signal, line in entries if entry_key == key},
            key=lambda pair: (pair[0], pair[1].location, pair[1].detail),
        )
        evidence = [line for _test_path, line in samples[:_MAX_EVIDENCE_PER_CASE]]
        cases.append((
            f"broad::{changed_path}::{symbol}",
            "broad_impact",
            f"{changed_path}::{symbol}",
            f"used by {count} test files",
            f"Run the full test suite: `{symbol}` is reachable from {count} test files",
            evidence,
        ))
    return cases


def _api_cases(report: ChangeImpactReport):
    cases = []
    for item in report.api_candidates:
        removed = not item.head_route_lines
        location = _location(item.handler_path, item.head_route_lines, item.base_route_lines)
        check = (
            f"Confirm no client still depends on `{item.method} {item.route_path}` (route removed)"
            if removed
            else f"Exercise `{item.method} {item.route_path}` and check status codes and response shape"
        )
        cases.append((
            f"api::{item.method}::{item.route_path}::{item.handler_path}::{item.handler_symbol}",
            "api",
            f"{item.method} {item.route_path}",
            "route handler changed",
            check,
            [EvidenceLine("route handler changed", location, f"handler `{item.handler_symbol}`")],
        ))
    return cases


def _documentation_cases(report: ChangeImpactReport):
    grouped: dict[str, list[EvidenceLine]] = {}
    for item in report.documentation_candidates:
        grouped.setdefault(item.documentation_path, []).append(EvidenceLine(
            "doc references changed symbol",
            _location(item.documentation_path, item.head_reference_lines, item.base_reference_lines),
            f"mentions `{item.changed_symbol}` (`{item.changed_module_path}`)",
        ))
    return [
        (
            f"doc::{path}",
            "documentation",
            path,
            "doc references changed symbol",
            "Re-read the referenced sections and update them if behavior or names changed",
            sorted(lines, key=lambda line: (line.location, line.detail))[:_MAX_EVIDENCE_PER_CASE],
        )
        for path, lines in sorted(grouped.items())
    ]


def _coverage_gap_cases(report: ChangeImpactReport):
    covered = {
        (item.changed_module_path, item.changed_symbol)
        for collection in (
            report.test_call_candidates,
            report.test_call_path_candidates,
            report.test_call_two_hop_candidates,
            report.symbol_test_candidates,
            report.reexport_test_candidates,
        )
        for item in collection
    }
    covered.update(
        (item.changed_module_path, item.changed_class) for item in report.method_test_candidates
    )
    cases = []
    for symbol in report.changed_symbols:
        if (
            symbol.change == "removed"
            or "." in symbol.qualified_name
            or is_test_module(symbol.path)
            or (symbol.path, symbol.qualified_name) in covered
        ):
            continue
        lines = symbol.head_lines or symbol.base_lines
        location = f"{symbol.path}:{lines[0]}" if lines else symbol.path
        cases.append((
            f"gap::{symbol.path}::{symbol.qualified_name}",
            "coverage_gap",
            f"{symbol.path}::{symbol.qualified_name}",
            "no static test evidence",
            f"Identify or add a test that exercises `{symbol.qualified_name}` ({symbol.change})",
            [EvidenceLine("no static test evidence", location, f"{symbol.kind} {symbol.change}")],
        ))
    return cases


def build_review_test_cases(report: ChangeImpactReport) -> tuple[ReviewTestCase, ...]:
    """Derive deterministic, numbered review test cases from a report."""
    raw = [*_test_cases(report), *_broad_impact_cases(report), *_api_cases(report), *_documentation_cases(report), *_coverage_gap_cases(report)]
    return tuple(
        ReviewTestCase(
            case_id=f"CG-{index:03d}",
            area=area,
            target=target,
            strongest_signal=signal,
            suggested_check=check,
            evidence=tuple(evidence),
        )
        for index, (_key, area, target, signal, check, evidence) in enumerate(raw, start=1)
    )
