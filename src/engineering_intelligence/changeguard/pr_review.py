"""Read-only ChangeGuard review of a GitHub pull request.

Data flow:

1. Read PR metadata (base/head SHAs) from the GitHub REST API.
2. Fetch both commits into a local bare Git cache (no checkout).
3. Use the merge base as the comparison base, matching GitHub's PR diff.
4. Snapshot both commits from the Git object store, parse, build graphs.
5. Compare graphs and derive numbered review test cases.

Nothing is written to GitHub. Repository content is read as data only.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from uuid import NAMESPACE_URL, uuid5

from engineering_intelligence.changeguard.review import (
    ReviewTestCase,
    build_review_test_cases,
)
from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.graph.impact import ChangeImpactReport, compare_graphs
from engineering_intelligence.graph.imports import CodeGraph, build_import_graph
from engineering_intelligence.ingestion import IngestionLimits, snapshot_git_commit
from engineering_intelligence.integrations.github import (
    PullRequest,
    RepositoryName,
    Transport,
    fetch_pull_request,
    fetch_pull_request_commits,
)
from engineering_intelligence.parsing import parse_snapshot


@dataclass(frozen=True)
class PullRequestReview:
    """Everything needed to render a review document for one PR."""

    pull_request: PullRequest
    merge_base_sha: str
    base_graph: CodeGraph
    head_graph: CodeGraph
    report: ChangeImpactReport
    test_cases: tuple[ReviewTestCase, ...]

    def change_counts(self) -> dict[str, int]:
        return {
            "changed_files": len(self.report.changed_files),
            "changed_modules": len(self.report.changed_modules),
            "changed_symbols": len(self.report.changed_symbols),
            "import_impacts": len(self.report.import_impacts),
            "test_cases": len(self.test_cases),
        }


def repository_identity(name: RepositoryName) -> Repository:
    """A stable logical repository record derived from the GitHub URL."""
    return Repository.create(name.full_name, repository_id=uuid5(NAMESPACE_URL, name.clone_url))


def build_commit_graph(git_dir, repository: Repository, commit_sha: str, limits: IngestionLimits) -> CodeGraph:
    revision = Revision(repository_id=repository.id, commit_sha=commit_sha)
    snapshot = snapshot_git_commit(git_dir, repository, revision, limits=limits)
    return build_import_graph(repository, revision, parse_snapshot(snapshot))


def review_commits(
    git_dir,
    repository: Repository,
    pull_request: PullRequest,
    merge_base_sha: str,
    *,
    limits: IngestionLimits = IngestionLimits(),
) -> PullRequestReview:
    """Compare the merge base with the PR head from an existing Git cache."""
    base_graph = build_commit_graph(git_dir, repository, merge_base_sha, limits)
    head_graph = build_commit_graph(git_dir, repository, pull_request.head_sha, limits)
    report = compare_graphs(base_graph, head_graph)
    return PullRequestReview(
        pull_request=pull_request,
        merge_base_sha=merge_base_sha,
        base_graph=base_graph,
        head_graph=head_graph,
        report=report,
        test_cases=build_review_test_cases(report),
    )


def review_pull_request(
    repository: str,
    number: int,
    *,
    cache_root: str | os.PathLike[str],
    token: str | None = None,
    transport: Transport | None = None,
    limits: IngestionLimits = IngestionLimits(),
) -> PullRequestReview:
    """Run the full read-only review for ``owner/name#number``."""
    name = RepositoryName.parse(repository)
    pull_request = fetch_pull_request(name, number, token=token, transport=transport)
    git_dir, base_sha = fetch_pull_request_commits(cache_root, pull_request, token=token)
    return review_commits(git_dir, repository_identity(name), pull_request, base_sha, limits=limits)
