"""Command line: ``python -m engineering_intelligence.changeguard review owner/name 123``.

Reads a GitHub pull request (read-only), runs ChangeGuard, and writes a
Markdown review test-case document. ``GITHUB_TOKEN`` is read from the
environment only (never a flag, so it stays out of shell history).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import sys

from engineering_intelligence.changeguard.document import document_filename, render_review_document
from engineering_intelligence.changeguard.pr_review import review_pull_request
from engineering_intelligence.changeguard.summary import (
    DEFAULT_CLAUDE_MODEL,
    ClaudeSummaryProvider,
    OfflineSummaryProvider,
    SummaryError,
    build_evidence_pack,
    summarize,
)
from engineering_intelligence.ingestion import IngestionError
from engineering_intelligence.integrations.github import GitFetchError, GitHubError


DEFAULT_OUTPUT_DIR = Path("tests/local/changeguard-test")
DEFAULT_CACHE_DIR = Path("~/.cache/engineering-intelligence/git")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m engineering_intelligence.changeguard",
        description="Read-only ChangeGuard review of a GitHub pull request.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    review = commands.add_parser("review", help="review one pull request")
    review.add_argument("repository", help="GitHub repository as owner/name")
    review.add_argument("number", type=int, help="pull request number")
    review.add_argument(
        "--summary",
        choices=("claude", "offline", "none"),
        default=os.environ.get("EIP_SUMMARY_PROVIDER", "claude"),
        help="reviewer summary provider (default: claude; env EIP_SUMMARY_PROVIDER)",
    )
    review.add_argument(
        "--model",
        default=os.environ.get("EIP_CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL),
        help=f"Claude model for --summary claude (default: {DEFAULT_CLAUDE_MODEL})",
    )
    review.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    review.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    review.add_argument("--stdout", action="store_true", help="print the document instead of writing it")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN") or None
    try:
        review = review_pull_request(
            args.repository, args.number, cache_root=args.cache_dir, token=token
        )
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (GitHubError, GitFetchError, IngestionError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    summary = None
    if args.summary != "none":
        provider = (
            ClaudeSummaryProvider(model=args.model)
            if args.summary == "claude"
            else OfflineSummaryProvider()
        )
        pack = build_evidence_pack(
            repository=review.pull_request.repository.full_name,
            pull_request=review.pull_request.number,
            title=review.pull_request.title,
            change_counts=review.change_counts(),
            cases=review.test_cases,
        )
        try:
            summary = summarize(provider, pack)
        except SummaryError as error:
            print(f"error: summary failed: {error}", file=sys.stderr)
            return 1

    document = render_review_document(
        review, generated_on=datetime.now(timezone.utc).date(), summary=summary
    )
    if args.stdout:
        print(document)
        return 0
    args.output_dir.mkdir(parents=True, exist_ok=True)
    path = args.output_dir / document_filename(review)
    path.write_text(document, encoding="utf-8")
    print(f"wrote {path} ({len(review.test_cases)} review test cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
