import re

FULL_COMMIT_SHA = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")


def validate_full_commit_sha(commit_sha):
    """Reject abbreviated commit hashes before persistence."""
    return bool(FULL_COMMIT_SHA.fullmatch(commit_sha))
