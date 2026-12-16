"""Evaluate ChangeGuard test prediction on real, merged GitHub pull requests.

Question answered: *before the author edited any tests, would ChangeGuard have
pointed at the test files they ended up changing?*

Method (per pull request):

1. Fetch the merge base and PR head read-only (same path as ``review``).
2. Snapshot both commits from the Git object store.
3. Hold out the PR's test edits: build a head snapshot whose test files are
   restored to their merge-base content (tests added by the PR are removed).
   Only source changes remain, so a test cannot be predicted merely because
   the author edited it.
4. Run ChangeGuard on merge base vs held-out head; collect predicted test files.
5. Ground truth: test files that exist at the merge base and that the PR
   modified or deleted. Tests the PR *added* cannot be named in advance and
   are reported separately, not scored.

Precision here is "edit precision": a predicted test the author did not edit
may still be relevant, so the number is a lower bound on usefulness.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import time

from engineering_intelligence.changeguard.pr_review import repository_identity
from engineering_intelligence.changeguard.review import build_review_test_cases
from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.evaluation.changeguard import evaluate_candidates
from engineering_intelligence.graph.impact import compare_graphs
from engineering_intelligence.graph.imports import build_import_graph
from engineering_intelligence.ingestion import (
    IngestionLimits,
    RepositorySnapshot,
    snapshot_git_commit,
)
from engineering_intelligence.ingestion.snapshot import snapshot_from_contents
from engineering_intelligence.integrations.github import (
    PullRequest,
    RepositoryName,
    Transport,
    fetch_pull_request,
    fetch_pull_request_commits,
)
from engineering_intelligence.parsing import parse_snapshot
from engineering_intelligence.parsing.python_ast import is_test_module


@dataclass(frozen=True)
class TestEditSplit:
    """How a PR touched test files, relative to the merge base."""

    edited_existing: tuple[str, ...]
    added: tuple[str, ...]


@dataclass(frozen=True)
class RealPullRequestResult:
    """Scored outcome for one pull request."""

    repository: str
    number: int
    title: str
    merge_base_sha: str
    head_sha: str
    changed_source_files: int
    edited_tests: tuple[str, ...]
    added_tests: tuple[str, ...]
    predicted_tests: tuple[str, ...]
    hits: tuple[str, ...]
    precision: float
    recall: float
    coverage_gap_cases: int
    broad_impact_cases: int
    seconds: float

    def to_dict(self) -> dict:
        return asdict(self)


def _contents(snapshot: RepositorySnapshot) -> dict[str, bytes]:
    return {file.path: file.content for file in snapshot.files}


def split_test_edits(base: RepositorySnapshot, head: RepositorySnapshot) -> TestEditSplit:
    """Classify test files the PR changed: edited/deleted existing vs newly added."""
    base_digests = {file.path: file.sha256 for file in base.files if is_test_module(file.path)}
    head_digests = {file.path: file.sha256 for file in head.files if is_test_module(file.path)}
    edited = sorted(
        path for path, digest in base_digests.items() if head_digests.get(path) != digest
    )
    added = sorted(set(head_digests) - set(base_digests))
    return TestEditSplit(edited_existing=tuple(edited), added=tuple(added))


def hold_out_test_edits(base: RepositorySnapshot, head: RepositorySnapshot) -> RepositorySnapshot:
    """Return ``head`` with every test file restored to its ``base`` content.

    The result is an analysis-only snapshot bound to the head revision: it is
    never persisted and does not correspond to a real commit.
    """
    base_files = _contents(base)
    contents = {path: data for path, data in _contents(head).items() if not is_test_module(path)}
    contents.update({path: data for path, data in base_files.items() if is_test_module(path)})
    held_out = snapshot_from_contents(contents)
    return RepositorySnapshot(
        files=held_out.files,
        sha256=held_out.sha256,
        total_bytes=held_out.total_bytes,
        repository_id=head.repository_id,
        revision_sha=head.revision_sha,
    )


def _changed_source_count(base: RepositorySnapshot, head: RepositorySnapshot) -> int:
    base_digests = {f.path: f.sha256 for f in base.files if not is_test_module(f.path)}
    head_digests = {f.path: f.sha256 for f in head.files if not is_test_module(f.path)}
    return sum(
        1
        for path in set(base_digests) | set(head_digests)
        if path.endswith(".py") and base_digests.get(path) != head_digests.get(path)
    )


def evaluate_commits(
    git_dir,
    repository: Repository,
    pull_request: PullRequest,
    merge_base_sha: str,
    *,
    limits: IngestionLimits = IngestionLimits(),
) -> RealPullRequestResult:
    """Score ChangeGuard on one PR whose commits are already in ``git_dir``."""
    started = time.perf_counter()
    base_revision = Revision(repository_id=repository.id, commit_sha=merge_base_sha)
    head_revision = Revision(repository_id=repository.id, commit_sha=pull_request.head_sha)
    base = snapshot_git_commit(git_dir, repository, base_revision, limits=limits)
    head = snapshot_git_commit(git_dir, repository, head_revision, limits=limits)

    split = split_test_edits(base, head)
    held_out = hold_out_test_edits(base, head)
    base_graph = build_import_graph(repository, base_revision, parse_snapshot(base))
    head_graph = build_import_graph(repository, head_revision, parse_snapshot(held_out))
    cases = build_review_test_cases(compare_graphs(base_graph, head_graph))

    predicted = sorted({case.target for case in cases if case.area == "test"})
    metrics = evaluate_candidates(predicted, split.edited_existing)
    return RealPullRequestResult(
        repository=pull_request.repository.full_name,
        number=pull_request.number,
        title=pull_request.title,
        merge_base_sha=merge_base_sha,
        head_sha=pull_request.head_sha,
        changed_source_files=_changed_source_count(base, head),
        edited_tests=split.edited_existing,
        added_tests=split.added,
        predicted_tests=tuple(predicted),
        hits=tuple(sorted(set(predicted) & set(split.edited_existing))),
        precision=metrics.precision,
        recall=metrics.recall,
        coverage_gap_cases=sum(1 for case in cases if case.area == "coverage_gap"),
        broad_impact_cases=sum(1 for case in cases if case.area == "broad_impact"),
        seconds=round(time.perf_counter() - started, 2),
    )


def evaluate_pull_request(
    repository: str,
    number: int,
    *,
    cache_root,
    token: str | None = None,
    transport: Transport | None = None,
    limits: IngestionLimits = IngestionLimits(),
) -> RealPullRequestResult:
    """Fetch one PR read-only and score ChangeGuard's held-out test prediction."""
    name = RepositoryName.parse(repository)
    pull_request = fetch_pull_request(name, number, token=token, transport=transport)
    git_dir, merge_base_sha = fetch_pull_request_commits(cache_root, pull_request, token=token)
    return evaluate_commits(
        git_dir, repository_identity(name), pull_request, merge_base_sha, limits=limits
    )


def evaluate_pinned_pull_request(
    entry: dict,
    *,
    cache_root,
    token: str | None = None,
    limits: IngestionLimits = IngestionLimits(),
) -> RealPullRequestResult:
    """Score a corpus entry with pinned SHAs: Git fetch only, no API call.

    The merge base stands in for the PR base SHA, so the fetch verifies the
    pinned head and the comparison base is unchanged.
    """
    name = RepositoryName.parse(entry["repository"])
    pull_request = PullRequest(
        repository=name,
        number=int(entry["number"]),
        title=str(entry.get("title", "")),
        state="closed",
        html_url=f"https://github.com/{name.full_name}/pull/{int(entry['number'])}",
        base_ref="",
        base_sha=entry["merge_base_sha"],
        head_sha=entry["head_sha"],
        changed_files=None,
    )
    git_dir, merge_base_sha = fetch_pull_request_commits(cache_root, pull_request, token=token)
    return evaluate_commits(
        git_dir, repository_identity(name), pull_request, merge_base_sha, limits=limits
    )


@dataclass(frozen=True)
class AggregateMetrics:
    """Corpus-level numbers over scorable PRs (at least one edited existing test)."""

    pull_requests: int
    scorable: int
    micro_precision: float
    micro_recall: float
    macro_recall: float
    prs_with_hit: int
    prs_with_no_prediction: int
    prs_with_broad_impact: int


def aggregate(results: list[RealPullRequestResult]) -> AggregateMetrics:
    scorable = [r for r in results if r.edited_tests]
    hits = sum(len(r.hits) for r in scorable)
    predicted = sum(len(r.predicted_tests) for r in scorable)
    relevant = sum(len(r.edited_tests) for r in scorable)
    return AggregateMetrics(
        pull_requests=len(results),
        scorable=len(scorable),
        micro_precision=hits / predicted if predicted else 0.0,
        micro_recall=hits / relevant if relevant else 0.0,
        macro_recall=sum(r.recall for r in scorable) / len(scorable) if scorable else 0.0,
        prs_with_hit=sum(1 for r in scorable if r.hits),
        prs_with_no_prediction=sum(1 for r in results if not r.predicted_tests),
        prs_with_broad_impact=sum(1 for r in results if r.broad_impact_cases),
    )


def _format_markdown(results: list[RealPullRequestResult], summary: AggregateMetrics) -> str:
    lines = [
        "| PR | Source files | Edited tests | Added tests | Predicted | Hits | Recall | Precision | Broad | Gaps | Seconds |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        scored = bool(r.edited_tests)
        lines.append(
            f"| {r.repository}#{r.number} | {r.changed_source_files} | {len(r.edited_tests)} "
            f"| {len(r.added_tests)} | {len(r.predicted_tests)} | {len(r.hits)} "
            f"| {f'{r.recall:.2f}' if scored else 'n/a'} "
            f"| {f'{r.precision:.2f}' if scored and r.predicted_tests else 'n/a'} "
            f"| {r.broad_impact_cases} | {r.coverage_gap_cases} | {r.seconds:.1f} |"
        )
    lines += [
        "",
        f"Scorable PRs: {summary.scorable}/{summary.pull_requests}. "
        f"Micro recall {summary.micro_recall:.2f}, micro precision {summary.micro_precision:.2f}, "
        f"macro recall {summary.macro_recall:.2f}. "
        f"PRs with at least one hit: {summary.prs_with_hit}/{summary.scorable}. "
        f"PRs with a broad-impact case: {summary.prs_with_broad_impact}/{summary.pull_requests}.",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json
    import os
    from pathlib import Path
    import sys

    from engineering_intelligence.ingestion import IngestionError
    from engineering_intelligence.integrations.github import GitFetchError, GitHubError

    parser = argparse.ArgumentParser(
        prog="python -m engineering_intelligence.evaluation.real_prs",
        description="Score ChangeGuard test prediction on real merged PRs (read-only).",
    )
    parser.add_argument("corpus", type=Path, help="JSON list of {repository, number}")
    parser.add_argument("--only", action="append", default=[], help="owner/name#number (repeatable)")
    parser.add_argument("--json-out", type=Path, help="write per-PR results and aggregate as JSON")
    parser.add_argument("--cache-dir", type=Path, default=Path("~/.cache/engineering-intelligence/git"))
    args = parser.parse_args(argv)

    corpus = json.loads(args.corpus.read_text(encoding="utf-8"))["pull_requests"]
    if args.only:
        wanted = set(args.only)
        corpus = [e for e in corpus if f"{e['repository']}#{e['number']}" in wanted]
    token = os.environ.get("GITHUB_TOKEN") or None

    results: list[RealPullRequestResult] = []
    failures: list[dict] = []
    for entry in corpus:
        label = f"{entry['repository']}#{entry['number']}"
        print(f"evaluating {label}", file=sys.stderr)
        try:
            cache_root = args.cache_dir.expanduser()
            if "head_sha" in entry and "merge_base_sha" in entry:
                result = evaluate_pinned_pull_request(entry, cache_root=cache_root, token=token)
            else:
                result = evaluate_pull_request(
                    entry["repository"], entry["number"], cache_root=cache_root, token=token
                )
            results.append(result)
        except (GitHubError, GitFetchError, IngestionError, ValueError) as error:
            failures.append({"pull_request": label, "error": str(error)})
            print(f"  failed: {error}", file=sys.stderr)

    summary = aggregate(results)
    print(_format_markdown(results, summary))
    if failures:
        print(f"\nFailed: {', '.join(f['pull_request'] for f in failures)}")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(
                {
                    "aggregate": asdict(summary),
                    "results": [r.to_dict() for r in results],
                    "failures": failures,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
