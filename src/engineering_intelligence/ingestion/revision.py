"""Bind a local snapshot to an immutable Git commit without running repo code."""

import hashlib
import os
from pathlib import Path, PurePosixPath
import selectors
import subprocess
import time

from engineering_intelligence.domain.repositories import Repository, Revision
from engineering_intelligence.ingestion.snapshot import (
    IngestionError,
    IngestionLimitExceeded,
    IngestionLimits,
    InvalidRepositoryRoot,
    RepositorySnapshot,
    UnsafeRepositoryEntry,
    should_include_source_path,
    snapshot_paths,
)


class GitOperationError(IngestionError):
    """A bounded, read-only Git metadata operation failed."""


class RevisionCheckoutMismatch(IngestionError):
    """The selected checkout does not match the requested commit revision."""


def _git_environment() -> dict[str, str]:
    """Avoid ambient Git directory/config overrides for metadata reads."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_NO_REPLACE_OBJECTS": "1",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    return environment


def _run_git_metadata(
    root: Path,
    arguments: tuple[str, ...],
    *,
    output_limit: int,
    timeout_seconds: float = 15.0,
) -> bytes:
    """Run a fixed Git metadata command with bounded output and wall time."""
    try:
        process = subprocess.Popen(
            ["git", "-c", "core.fsmonitor=false", "-C", str(root), *arguments],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=_git_environment(),
        )
    except OSError as error:
        raise GitOperationError("Git could not be started for revision verification") from error

    assert process.stdout is not None
    output = bytearray()
    deadline = time.monotonic() + timeout_seconds
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise GitOperationError("Git metadata operation exceeded its time limit")
            chunk = os.read(process.stdout.fileno(), min(65_536, output_limit - len(output) + 1))
            if not chunk:
                break
            output.extend(chunk)
            if len(output) > output_limit:
                raise IngestionLimitExceeded("Git metadata output exceeded its configured limit")

        remaining = max(0.01, deadline - time.monotonic())
        try:
            return_code = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired as error:
            raise GitOperationError("Git metadata operation exceeded its time limit") from error
        if return_code != 0:
            raise GitOperationError("Git could not verify the requested repository revision")
        return bytes(output)
    except BaseException:
        if process.poll() is None:
            process.kill()
        process.wait()
        raise
    finally:
        selector.close()
        process.stdout.close()


def _tree_blobs(root: Path, commit_sha: str, limits: IngestionLimits) -> dict[str, str]:
    tree = _run_git_metadata(
        root,
        ("ls-tree", "-rz", "--full-tree", commit_sha),
        output_limit=limits.max_git_metadata_bytes,
    )
    blobs: dict[str, str] = {}
    entry_count = 0
    for raw_entry in tree.split(b"\0"):
        if not raw_entry:
            continue
        entry_count += 1
        if entry_count > limits.max_entries:
            raise IngestionLimitExceeded(
                f"Git tree exceeds the {limits.max_entries}-entry limit"
            )
        metadata, separator, raw_path = raw_entry.partition(b"\t")
        if not separator:
            raise GitOperationError("Git returned an invalid tree entry")
        try:
            mode, object_type, object_id = metadata.split(b" ")
        except ValueError as error:
            raise GitOperationError("Git returned an invalid tree entry") from error
        if mode not in {b"100644", b"100755"} or object_type != b"blob":
            continue
        path = os.fsdecode(raw_path)
        pure_path = PurePosixPath(path)
        if pure_path.is_absolute() or ".." in pure_path.parts:
            raise UnsafeRepositoryEntry("Git tree contains an unsafe repository path")
        if should_include_source_path(path):
            blobs[path] = object_id.decode("ascii")
    return blobs


def _git_blob_sha(content: bytes, algorithm: str) -> str:
    digest = hashlib.new(algorithm)
    digest.update(f"blob {len(content)}\0".encode("ascii"))
    digest.update(content)
    return digest.hexdigest()


def snapshot_git_revision(
    root: str | os.PathLike[str],
    repository: Repository,
    revision: Revision,
    *,
    limits: IngestionLimits = IngestionLimits(),
) -> RepositorySnapshot:
    """Snapshot the allowlisted files of ``revision`` from a checkout at that commit.

    Git is used only to read the repository root, HEAD, and commit tree. The
    commit tree defines the file set, so ignored or untracked working-tree
    files (for example ``.pytest_cache/``) are never read. Each listed file is
    hashed with Git's blob-object algorithm and must match the tree; repository
    source, hooks, and filters are not executed.
    """
    if repository.id != revision.repository_id:
        raise RevisionCheckoutMismatch("revision belongs to a different repository")
    try:
        resolved_root = Path(root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise InvalidRepositoryRoot("repository root does not exist or cannot be resolved") from error
    if not resolved_root.is_dir():
        raise InvalidRepositoryRoot("repository root must be a directory")

    git_root = os.fsdecode(_run_git_metadata(
        resolved_root,
        ("rev-parse", "--show-toplevel"),
        output_limit=4096,
    )).strip()
    if Path(git_root).resolve() != resolved_root:
        raise RevisionCheckoutMismatch("selected directory is not the Git repository root")

    head = _run_git_metadata(
        resolved_root,
        ("rev-parse", "--verify", "HEAD^{commit}"),
        output_limit=256,
    ).decode("ascii", errors="strict").strip()
    if head != revision.commit_sha:
        raise RevisionCheckoutMismatch("checkout HEAD does not match the requested revision")

    expected_blobs = _tree_blobs(resolved_root, revision.commit_sha, limits)
    try:
        snapshot = snapshot_paths(resolved_root, expected_blobs, limits=limits)
    except IngestionLimitExceeded:
        raise
    except IngestionError as error:
        raise RevisionCheckoutMismatch(
            "checkout is missing or replaces a file from the requested commit tree"
        ) from error
    snapshot_files = {item.path: item for item in snapshot.files}

    algorithm = "sha1" if len(revision.commit_sha) == 40 else "sha256"
    for path, item in snapshot_files.items():
        if _git_blob_sha(item.content, algorithm) != expected_blobs[path]:
            raise RevisionCheckoutMismatch(
                f"working-tree bytes differ from the requested revision at {path!r}"
            )

    return RepositorySnapshot(
        files=snapshot.files,
        sha256=snapshot.sha256,
        total_bytes=snapshot.total_bytes,
        repository_id=repository.id,
        revision_sha=revision.commit_sha,
    )
