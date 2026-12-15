"""Read-only GitHub pull request access.

Only two operations exist: read one pull request's metadata from the REST API
and fetch its base and head commits into a local bare Git cache. Nothing is
written to GitHub. PR text is treated as untrusted data; only the bounded,
single-line title is retained.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
from typing import Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from engineering_intelligence.ingestion.revision import _git_environment


_OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\Z")
_REPOSITORY = re.compile(r"[A-Za-z0-9._-]{1,100}\Z")
_FULL_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_API_ROOT = "https://api.github.com"
_MAX_RESPONSE_BYTES = 2_000_000
_MAX_TITLE_CHARS = 200

# A transport takes (url, headers) and returns (status, body bytes). The
# default uses urllib; tests inject a fake so no network is used.
Transport = Callable[[str, Mapping[str, str]], tuple[int, bytes]]


class GitHubError(RuntimeError):
    """GitHub metadata could not be read or failed validation."""


class GitFetchError(RuntimeError):
    """Commits could not be fetched into the local Git cache."""


@dataclass(frozen=True)
class RepositoryName:
    """A validated ``owner/name`` GitHub repository identifier."""

    owner: str
    name: str

    @classmethod
    def parse(cls, value: str) -> "RepositoryName":
        owner, separator, name = value.strip().partition("/")
        if not separator or not _OWNER.fullmatch(owner) or not _REPOSITORY.fullmatch(name):
            raise ValueError("repository must look like 'owner/name'")
        if name in {".", ".."} or name.endswith(".git"):
            raise ValueError("repository name is not valid")
        return cls(owner, name)

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def clone_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.name}.git"


@dataclass(frozen=True)
class PullRequest:
    """The subset of pull request metadata ChangeGuard needs."""

    repository: RepositoryName
    number: int
    title: str
    state: str
    html_url: str
    base_ref: str
    base_sha: str
    head_sha: str
    changed_files: int | None


def _single_line(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    text = " ".join(
        "".join(" " if ord(character) < 32 or ord(character) == 127 else character for character in value).split()
    )
    return text[:limit]


def _urllib_transport(url: str, headers: Mapping[str, str]) -> tuple[int, bytes]:
    request = Request(url, headers=dict(headers), method="GET")
    try:
        with urlopen(request, timeout=20) as response:  # noqa: S310 - fixed https API root
            body = response.read(_MAX_RESPONSE_BYTES + 1)
            return response.status, body
    except HTTPError as error:
        return error.code, b""
    except URLError as error:
        raise GitHubError("GitHub API could not be reached") from error


def fetch_pull_request(
    repository: RepositoryName,
    number: int,
    *,
    token: str | None = None,
    transport: Transport | None = None,
) -> PullRequest:
    """Read one pull request's metadata. Never writes to GitHub."""
    if not isinstance(number, int) or isinstance(number, bool) or not 0 < number < 10_000_000:
        raise ValueError("pull request number must be a positive integer")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "engineering-intelligence-platform",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"{_API_ROOT}/repos/{repository.owner}/{repository.name}/pulls/{number}"
    status, body = (transport or _urllib_transport)(url, headers)
    if status == 404:
        raise GitHubError("pull request not found, or the token cannot read it")
    if status in {401, 403}:
        raise GitHubError("GitHub denied the request (authentication or rate limit)")
    if status != 200:
        raise GitHubError(f"GitHub API returned HTTP {status}")
    if len(body) > _MAX_RESPONSE_BYTES:
        raise GitHubError("GitHub API response exceeded the size limit")
    try:
        payload = json.loads(body)
        base = payload["base"]
        head = payload["head"]
        base_sha = base["sha"]
        head_sha = head["sha"]
        base_repo = base["repo"]["full_name"]
    except (ValueError, KeyError, TypeError) as error:
        raise GitHubError("GitHub API returned an unexpected pull request shape") from error
    if not isinstance(base_sha, str) or not _FULL_SHA.fullmatch(base_sha):
        raise GitHubError("pull request base SHA is invalid")
    if not isinstance(head_sha, str) or not _FULL_SHA.fullmatch(head_sha):
        raise GitHubError("pull request head SHA is invalid")
    if not isinstance(base_repo, str) or base_repo.lower() != repository.full_name.lower():
        raise GitHubError("pull request base repository does not match the request")
    changed_files = payload.get("changed_files")
    return PullRequest(
        repository=repository,
        number=number,
        title=_single_line(payload.get("title"), _MAX_TITLE_CHARS),
        state=_single_line(payload.get("state"), 20),
        html_url=f"https://github.com/{repository.full_name}/pull/{number}",
        base_ref=_single_line(base.get("ref"), 255),
        base_sha=base_sha,
        head_sha=head_sha,
        changed_files=changed_files if isinstance(changed_files, int) else None,
    )


def _git_auth_environment(token: str | None) -> dict[str, str]:
    """Pass a token through Git config environment variables, never argv."""
    environment = _git_environment()
    if token:
        credential = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
        environment.update(
            {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "http.https://github.com/.extraHeader",
                "GIT_CONFIG_VALUE_0": f"Authorization: Basic {credential}",
            }
        )
    return environment


def _run_git(arguments: list[str], environment: Mapping[str, str], timeout: float) -> str:
    try:
        result = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", *arguments],
            env=dict(environment),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GitFetchError("Git command failed to complete") from error
    if result.returncode != 0:
        raise GitFetchError("Git command failed")
    return result.stdout.decode("ascii", errors="replace").strip()


def ensure_bare_cache(cache_root: str | os.PathLike[str], repository: RepositoryName) -> Path:
    """Create (once) and return ``<cache_root>/<owner>__<name>.git``."""
    root = Path(cache_root).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    resolved_root = root.resolve(strict=True)
    git_dir = resolved_root / f"{repository.owner}__{repository.name}.git"
    if git_dir.is_symlink():
        raise GitFetchError("Git cache path must not be a symlink")
    if not git_dir.exists():
        _run_git(["init", "--quiet", "--bare", str(git_dir)], _git_environment(), 30)
    if not git_dir.resolve(strict=True).is_relative_to(resolved_root):
        raise GitFetchError("Git cache resolved outside its root")
    return git_dir


def fetch_commits(
    git_dir: Path,
    remote_url: str,
    refspecs: list[str],
    *,
    token: str | None = None,
    allow_local_remote: bool = False,
    timeout_seconds: float = 900.0,
) -> None:
    """Fetch refspecs from ``remote_url`` into a bare cache. Does not check out files.

    Only ``https://github.com/`` remotes are accepted unless a caller (tests)
    explicitly allows a local path. Tags, submodules, and hooks are not used.
    """
    if remote_url.startswith("https://github.com/"):
        protocol = ["-c", "protocol.allow=never", "-c", "protocol.https.allow=always"]
    elif allow_local_remote and Path(remote_url).is_dir():
        protocol = ["-c", "protocol.allow=never", "-c", "protocol.file.allow=always"]
    else:
        raise GitFetchError("only https://github.com remotes are supported")
    _run_git(
        [
            *protocol,
            "-C",
            str(git_dir),
            "fetch",
            "--quiet",
            "--no-tags",
            "--no-recurse-submodules",
            "--no-write-fetch-head",
            remote_url,
            *refspecs,
        ],
        _git_auth_environment(token),
        timeout_seconds,
    )


def resolve_ref(git_dir: Path, ref: str) -> str:
    sha = _run_git(
        ["-C", str(git_dir), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
        _git_environment(),
        30,
    )
    if not _FULL_SHA.fullmatch(sha):
        raise GitFetchError("fetched reference did not resolve to a commit")
    return sha


def merge_base(git_dir: Path, base_sha: str, head_sha: str) -> str:
    """Return the commit a pull request diff is computed from (as GitHub shows it)."""
    sha = _run_git(
        ["-C", str(git_dir), "merge-base", base_sha, head_sha],
        _git_environment(),
        120,
    )
    if not _FULL_SHA.fullmatch(sha):
        raise GitFetchError("base and head have no common ancestor")
    return sha


def fetch_pull_request_commits(
    cache_root: str | os.PathLike[str],
    pull_request: PullRequest,
    *,
    token: str | None = None,
    remote_url: str | None = None,
    allow_local_remote: bool = False,
) -> tuple[Path, str]:
    """Fetch base and head into the cache; return ``(git_dir, merge_base_sha)``.

    The head is fetched through ``refs/pull/<n>/head`` so pull requests from
    forks work. The fetched head must equal the SHA reported by the API, so a
    push during analysis fails instead of reporting on the wrong commit.
    """
    git_dir = ensure_bare_cache(cache_root, pull_request.repository)
    head_ref = f"refs/eip/pull/{pull_request.number}/head"
    base_ref = f"refs/eip/pull/{pull_request.number}/base"
    fetch_commits(
        git_dir,
        remote_url or pull_request.repository.clone_url,
        [
            f"+refs/pull/{pull_request.number}/head:{head_ref}",
            f"+{pull_request.base_sha}:{base_ref}",
        ],
        token=token,
        allow_local_remote=allow_local_remote,
    )
    if resolve_ref(git_dir, head_ref) != pull_request.head_sha:
        raise GitFetchError("pull request head moved during analysis; retry")
    if resolve_ref(git_dir, base_ref) != pull_request.base_sha:
        raise GitFetchError("fetched base does not match the pull request base SHA")
    return git_dir, merge_base(git_dir, pull_request.base_sha, pull_request.head_sha)
