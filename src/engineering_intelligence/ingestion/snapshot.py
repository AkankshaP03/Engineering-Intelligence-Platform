"""Create bounded, deterministic snapshots from a local repository directory.

The snapshot keeps source bytes in memory for the next parsing stage. It does
not persist source or send it to an external service.
"""

from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path, PurePosixPath
import stat
from typing import Iterable, Mapping
from uuid import UUID


_ALLOWED_SUFFIXES = frozenset(
    {
        ".c",
        ".cc",
        ".cfg",
        ".cpp",
        ".cs",
        ".css",
        ".go",
        ".h",
        ".hpp",
        ".html",
        ".ini",
        ".java",
        ".js",
        ".jsx",
        ".json",
        ".kt",
        ".md",
        ".php",
        ".py",
        ".pyi",
        ".rb",
        ".rs",
        ".rst",
        ".sh",
        ".sql",
        ".toml",
        ".ts",
        ".tsx",
        ".txt",
        ".xml",
        ".yaml",
        ".yml",
    }
)
_IGNORED_DIRECTORIES = frozenset(
    {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", "build"}
)
_IGNORED_FILE_NAMES = frozenset(
    {".env", ".npmrc", ".pypirc", ".netrc", "credentials", "secrets"}
)
_IGNORED_FILE_PREFIXES = (".env.", "id_rsa", "id_ed25519", "credentials.", "secrets.")


class IngestionError(ValueError):
    """Base class for expected ingestion failures."""


class InvalidRepositoryRoot(IngestionError):
    """The selected repository directory is missing or is not a directory."""


class IngestionLimitExceeded(IngestionError):
    """A configured snapshot size or file-count bound was exceeded."""


class UnsafeRepositoryEntry(IngestionError):
    """An entry resolved outside the selected repository root."""


@dataclass(frozen=True)
class IngestionLimits:
    """Memory and work bounds for a single snapshot operation."""

    max_files: int = 10_000
    max_file_bytes: int = 1_000_000
    max_total_bytes: int = 20_000_000
    max_entries: int = 50_000
    max_git_metadata_bytes: int = 32_000_000

    def __post_init__(self) -> None:
        values = (
            self.max_files,
            self.max_file_bytes,
            self.max_total_bytes,
            self.max_entries,
            self.max_git_metadata_bytes,
        )
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value <= 0
            for value in values
        ):
            raise ValueError("ingestion limits must be positive integers")


@dataclass(frozen=True)
class FileSnapshot:
    """One included file, identified by its root-relative POSIX path."""

    path: str
    size_bytes: int
    sha256: str
    content: bytes = field(repr=False)


@dataclass(frozen=True)
class RepositorySnapshot:
    """An immutable, location-independent description of selected files."""

    files: tuple[FileSnapshot, ...]
    sha256: str
    total_bytes: int
    repository_id: UUID | None = None
    revision_sha: str | None = None


def _is_ignored_file(name: str) -> bool:
    lowered = name.lower()
    return lowered in _IGNORED_FILE_NAMES or lowered.startswith(_IGNORED_FILE_PREFIXES)


def should_include_source_path(relative_path: str) -> bool:
    """Apply the snapshot suffix, directory, and filename policy to a path."""
    path = PurePosixPath(relative_path)
    return (
        not any(part in _IGNORED_DIRECTORIES for part in path.parts[:-1])
        and not _is_ignored_file(path.name)
        and path.suffix.lower() in _ALLOWED_SUFFIXES
    )


def _walk_error(error: OSError) -> None:
    raise IngestionError(f"could not inspect repository entry: {error}") from error


def _read_bounded(path: Path, limit: int) -> bytes:
    try:
        with path.open("rb") as source:
            content = source.read(limit + 1)
    except OSError as error:
        raise IngestionError(f"could not read repository file {path.name!r}") from error
    if len(content) > limit:
        raise IngestionLimitExceeded(
            f"file exceeds the {limit}-byte per-file limit: {path.name!r}"
        )
    return content


def _snapshot_digest(files: Iterable[FileSnapshot]) -> str:
    digest = hashlib.sha256()
    for item in files:
        path_bytes = item.path.encode("utf-8", errors="surrogateescape")
        digest.update(len(path_bytes).to_bytes(8, "big"))
        digest.update(path_bytes)
        digest.update(item.size_bytes.to_bytes(8, "big"))
        digest.update(bytes.fromhex(item.sha256))
    return digest.hexdigest()


def _resolve_root(root: str | os.PathLike[str]) -> Path:
    try:
        resolved_root = Path(root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise InvalidRepositoryRoot("repository root does not exist or cannot be resolved") from error
    if not resolved_root.is_dir():
        raise InvalidRepositoryRoot("repository root must be a directory")
    return resolved_root


def snapshot_from_contents(contents: Mapping[str, bytes]) -> RepositorySnapshot:
    """Build a sorted, digested snapshot from already-bounded path/byte pairs.

    Callers own path validation and resource limits; this function only gives
    every snapshot source (working tree or Git object store) the same file
    records and whole-snapshot digest.
    """
    files = tuple(
        FileSnapshot(
            path=path,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            content=content,
        )
        for path, content in sorted(contents.items())
    )
    return RepositorySnapshot(
        files=files,
        sha256=_snapshot_digest(files),
        total_bytes=sum(item.size_bytes for item in files),
    )


def snapshot_paths(
    root: str | os.PathLike[str],
    relative_paths: Iterable[str],
    *,
    limits: IngestionLimits = IngestionLimits(),
) -> RepositorySnapshot:
    """Read only the listed root-relative POSIX paths into a bounded snapshot.

    Used for Git-revision snapshots, where the commit tree (not the working
    directory listing) defines which files belong to the revision. Ignored or
    untracked working-tree files are therefore never read. Each listed path
    must be a regular, non-symlink file whose resolved location stays inside
    ``root``; a missing path raises ``IngestionError``.
    """
    resolved_root = _resolve_root(root)
    contents: dict[str, bytes] = {}
    total_bytes = 0
    for relative_path in sorted(set(relative_paths)):
        pure_path = PurePosixPath(relative_path)
        if (
            not relative_path
            or pure_path.is_absolute()
            or any(part in {"", ".", ".."} for part in pure_path.parts)
        ):
            raise UnsafeRepositoryEntry("snapshot path must be a normalized relative path")
        path = resolved_root.joinpath(*pure_path.parts)
        try:
            file_stat = path.lstat()
            resolved_path = path.resolve(strict=True)
            resolved_path.relative_to(resolved_root)
        except ValueError as error:
            raise UnsafeRepositoryEntry(
                f"repository file resolves outside the selected root: {pure_path.name!r}"
            ) from error
        except OSError as error:
            raise IngestionError(
                f"could not inspect repository file {pure_path.name!r}"
            ) from error
        if stat.S_ISLNK(file_stat.st_mode) or not stat.S_ISREG(file_stat.st_mode):
            raise UnsafeRepositoryEntry(
                f"repository entry is not a regular file: {pure_path.name!r}"
            )
        if len(contents) >= limits.max_files:
            raise IngestionLimitExceeded(f"snapshot exceeds the {limits.max_files}-file limit")
        if file_stat.st_size > limits.max_file_bytes:
            raise IngestionLimitExceeded(
                f"file exceeds the {limits.max_file_bytes}-byte per-file limit: "
                f"{pure_path.name!r}"
            )
        content = _read_bounded(path, limits.max_file_bytes)
        total_bytes += len(content)
        if total_bytes > limits.max_total_bytes:
            raise IngestionLimitExceeded(
                f"snapshot exceeds the {limits.max_total_bytes}-byte total limit"
            )
        contents[relative_path] = content

    return snapshot_from_contents(contents)


def snapshot_repository(
    root: str | os.PathLike[str],
    *,
    limits: IngestionLimits = IngestionLimits(),
) -> RepositorySnapshot:
    """Read an allowlisted, bounded, sorted snapshot of ``root``.

    Symlinks are skipped (including symlinks pointing inside the repository),
    common generated/vendor directories and likely secret files are excluded,
    and only known text-oriented suffixes are considered. Returned paths are
    relative to the repository and use POSIX separators on every platform.
    """
    resolved_root = _resolve_root(root)

    files: list[FileSnapshot] = []
    total_bytes = 0
    entries_seen = 0

    for current, directories, filenames in os.walk(
        resolved_root,
        topdown=True,
        followlinks=False,
        onerror=_walk_error,
    ):
        current_path = Path(current)
        entries_seen += len(directories) + len(filenames)
        if entries_seen > limits.max_entries:
            raise IngestionLimitExceeded(
                f"repository exceeds the {limits.max_entries}-entry traversal limit"
            )
        directories[:] = sorted(
            name
            for name in directories
            if name not in _IGNORED_DIRECTORIES
            and not (current_path / name).is_symlink()
        )

        for name in sorted(filenames):
            path = current_path / name
            if path.is_symlink() or _is_ignored_file(name):
                continue
            if path.suffix.lower() not in _ALLOWED_SUFFIXES:
                continue

            try:
                resolved_path = path.resolve(strict=True)
                resolved_path.relative_to(resolved_root)
                file_stat = path.stat(follow_symlinks=False)
            except ValueError as error:
                raise UnsafeRepositoryEntry(
                    f"repository file resolves outside the selected root: {name!r}"
                ) from error
            except OSError as error:
                raise IngestionError(f"could not inspect repository file {name!r}") from error

            if not stat.S_ISREG(file_stat.st_mode):
                continue
            if len(files) >= limits.max_files:
                raise IngestionLimitExceeded(
                    f"snapshot exceeds the {limits.max_files}-file limit"
                )
            if file_stat.st_size > limits.max_file_bytes:
                raise IngestionLimitExceeded(
                    f"file exceeds the {limits.max_file_bytes}-byte per-file limit: {name!r}"
                )

            content = _read_bounded(path, limits.max_file_bytes)
            total_bytes += len(content)
            if total_bytes > limits.max_total_bytes:
                raise IngestionLimitExceeded(
                    f"snapshot exceeds the {limits.max_total_bytes}-byte total limit"
                )

            relative_path = path.relative_to(resolved_root).as_posix()
            files.append(
                FileSnapshot(
                    path=relative_path,
                    size_bytes=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    content=content,
                )
            )

    files.sort(key=lambda item: item.path)
    frozen_files = tuple(files)
    return RepositorySnapshot(
        files=frozen_files,
        sha256=_snapshot_digest(frozen_files),
        total_bytes=total_bytes,
    )
