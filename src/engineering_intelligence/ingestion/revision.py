"""Bind a local snapshot to an immutable Git commit without running repo code."""

import hashlib
import os
from pathlib import Path, PurePosixPath
import selectors
import subprocess
import threading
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
    snapshot_from_contents,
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


def _run_git_with_input(
    root: Path,
    arguments: tuple[str, ...],
    input_bytes: bytes,
    *,
    output_limit: int,
    timeout_seconds: float = 120.0,
) -> bytes:
    """Run a fixed Git command that reads ``input_bytes`` on stdin, with bounds.

    A writer thread feeds stdin while the caller drains stdout so a large batch
    cannot deadlock on full pipe buffers. Output and wall time stay bounded.
    """
    try:
        process = subprocess.Popen(
            ["git", "-c", "core.fsmonitor=false", "-C", str(root), *arguments],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=_git_environment(),
        )
    except OSError as error:
        raise GitOperationError("Git could not be started for object reads") from error

    assert process.stdin is not None and process.stdout is not None

    def feed() -> None:
        try:
            process.stdin.write(input_bytes)
        except OSError:
            pass
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass

    writer = threading.Thread(target=feed, daemon=True)
    writer.start()
    output = bytearray()
    deadline = time.monotonic() + timeout_seconds
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise GitOperationError("Git object read exceeded its time limit")
            chunk = os.read(process.stdout.fileno(), min(1_048_576, output_limit - len(output) + 1))
            if not chunk:
                break
            output.extend(chunk)
            if len(output) > output_limit:
                raise IngestionLimitExceeded("Git object output exceeded its configured limit")
        remaining = max(0.01, deadline - time.monotonic())
        try:
            return_code = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired as error:
            raise GitOperationError("Git object read exceeded its time limit") from error
        if return_code != 0:
            raise GitOperationError("Git could not read the requested objects")
        return bytes(output)
    except BaseException:
        if process.poll() is None:
            process.kill()
        process.wait()
        raise
    finally:
        writer.join(timeout=1.0)
        selector.close()
        process.stdout.close()


def _tree_entries(
    root: Path, commit_sha: str, limits: IngestionLimits
) -> dict[str, tuple[str, int]]:
    """Return allowlisted regular-file blobs as ``path -> (object ID, size)``."""
    tree = _run_git_metadata(
        root,
        ("ls-tree", "-r", "-l", "-z", "--full-tree", commit_sha),
        output_limit=limits.max_git_metadata_bytes,
    )
    entries: dict[str, tuple[str, int]] = {}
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
            mode, object_type, object_id, raw_size = metadata.split()
        except ValueError as error:
            raise GitOperationError("Git returned an invalid tree entry") from error
        if mode not in {b"100644", b"100755"} or object_type != b"blob":
            continue
        path = os.fsdecode(raw_path)
        pure_path = PurePosixPath(path)
        if pure_path.is_absolute() or ".." in pure_path.parts:
            raise UnsafeRepositoryEntry("Git tree contains an unsafe repository path")
        if should_include_source_path(path):
            try:
                size = int(raw_size)
            except ValueError as error:
                raise GitOperationError("Git returned an invalid blob size") from error
            entries[path] = (object_id.decode("ascii"), size)
    return entries


def _tree_blobs(root: Path, commit_sha: str, limits: IngestionLimits) -> dict[str, str]:
    return {path: object_id for path, (object_id, _size) in _tree_entries(root, commit_sha, limits).items()}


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


def _resolve_commit(root: Path, commit_sha: str) -> None:
    resolved = _run_git_metadata(
        root,
        ("rev-parse", "--verify", "--quiet", f"{commit_sha}^{{commit}}"),
        output_limit=256,
    ).decode("ascii", errors="strict").strip()
    if resolved != commit_sha:
        raise RevisionCheckoutMismatch("commit is not present in the Git object store")


def snapshot_git_commit(
    git_dir: str | os.PathLike[str],
    repository: Repository,
    revision: Revision,
    *,
    limits: IngestionLimits = IngestionLimits(),
) -> RepositorySnapshot:
    """Snapshot ``revision`` directly from a Git object store, without a checkout.

    Works on bare repositories. The commit tree defines the allowlisted file
    set; blob sizes are checked against the limits before any content is read;
    blobs are read with ``git cat-file --batch`` (no filters, hooks, or
    working-tree state) and each is re-hashed to confirm its object ID.
    """
    if repository.id != revision.repository_id:
        raise RevisionCheckoutMismatch("revision belongs to a different repository")
    try:
        root = Path(git_dir).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise InvalidRepositoryRoot("Git directory does not exist or cannot be resolved") from error
    if not root.is_dir():
        raise InvalidRepositoryRoot("Git directory must be a directory")

    _resolve_commit(root, revision.commit_sha)
    entries = _tree_entries(root, revision.commit_sha, limits)
    if len(entries) > limits.max_files:
        raise IngestionLimitExceeded(f"snapshot exceeds the {limits.max_files}-file limit")
    total = 0
    for path, (_object_id, size) in entries.items():
        if size > limits.max_file_bytes:
            raise IngestionLimitExceeded(
                f"file exceeds the {limits.max_file_bytes}-byte per-file limit: "
                f"{PurePosixPath(path).name!r}"
            )
        total += size
        if total > limits.max_total_bytes:
            raise IngestionLimitExceeded(
                f"snapshot exceeds the {limits.max_total_bytes}-byte total limit"
            )

    ordered = sorted(entries.items())
    if not ordered:
        snapshot = snapshot_from_contents({})
    else:
        request = b"".join(object_id.encode("ascii") + b"\n" for _path, (object_id, _size) in ordered)
        header_budget = len(ordered) * 128
        output = _run_git_with_input(
            root,
            ("cat-file", "--batch"),
            request,
            output_limit=total + header_budget,
        )
        algorithm = "sha1" if len(revision.commit_sha) == 40 else "sha256"
        contents: dict[str, bytes] = {}
        offset = 0
        for path, (object_id, size) in ordered:
            newline = output.find(b"\n", offset)
            if newline < 0:
                raise GitOperationError("Git returned a truncated object batch")
            header = output[offset:newline].split()
            if len(header) != 3 or header[0].decode("ascii", "replace") != object_id or header[1] != b"blob":
                raise GitOperationError("Git returned an unexpected object in the batch")
            if int(header[2]) != size:
                raise GitOperationError("Git object size differs from its tree entry")
            start = newline + 1
            end = start + size
            if end + 1 > len(output) or output[end:end + 1] != b"\n":
                raise GitOperationError("Git returned a truncated object batch")
            content = output[start:end]
            if _git_blob_sha(content, algorithm) != object_id:
                raise RevisionCheckoutMismatch(f"object bytes do not match {path!r}")
            contents[path] = content
            offset = end + 1
        snapshot = snapshot_from_contents(contents)

    return RepositorySnapshot(
        files=snapshot.files,
        sha256=snapshot.sha256,
        total_bytes=snapshot.total_bytes,
        repository_id=repository.id,
        revision_sha=revision.commit_sha,
    )
