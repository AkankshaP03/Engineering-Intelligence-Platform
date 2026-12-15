# Safe Repository Ingestion: Stage 2

## What this component does

`engineering_intelligence.ingestion.snapshot_repository()` turns a selected local directory into an immutable in-memory snapshot for later parsing. Each entry contains a root-relative POSIX path, its byte size, a SHA-256 content digest, and the source bytes. The snapshot itself has a SHA-256 digest derived from the sorted paths, sizes, and file digests.

The component does not write files to the database, execute repository content, invoke an LLM, or expose an HTTP endpoint. Parsing will consume the returned bytes in a later milestone.

## Why these choices

- **Relative paths** avoid leaking machine-specific absolute paths and make outputs comparable across checkouts.
- **Sorted traversal and canonical hashing** make the same selected tree produce the same snapshot identity, regardless of filesystem enumeration order.
- **Allowlisted file suffixes** keep the first pass focused on common source and text files instead of ingesting every binary or generated artifact.
- **Symlinks are skipped** so a link inside a repository cannot pull an external file into the snapshot. This also avoids following symlink loops.
- **Resource limits** cap one file at 1 MB, the complete snapshot at 20 MB, and the file count at 10,000. Exceeding a limit fails the operation instead of returning a partial snapshot.
- **Source bytes stay in process memory** for this stage. They are not logged or persisted by this component.

The defaults are deliberately conservative for a local portfolio prototype: 10,000 included files, 50,000 traversed filesystem entries, 1 MB per file, and 20 MB total source bytes. `IngestionLimits` makes the bounds explicit and testable.

## Data flow

```text
Selected repository directory
        ↓ resolve and verify root
Sorted walk → skip ignored directories, names, suffixes, and symlinks
        ↓ enforce file and total limits
Read file bytes → per-file SHA-256
        ↓ sort by relative POSIX path
RepositorySnapshot(files, total_bytes, snapshot SHA-256)
        ↓
Later parser stage (not implemented yet)
```

If traversal, reading, or a size limit fails, the function raises an `IngestionError` subtype and returns no snapshot. The API does not call this function yet.

## Current policy and limitations

- Default ignored directories: `.git`, `.venv`, `venv`, `__pycache__`, `node_modules`, `dist`, and `build`.
- Default ignored secret-like names include `.env`, `.env.*`, `.npmrc`, `.pypirc`, `.netrc`, SSH private-key names, and common credential/secret names.
- This is a filename policy, not secret detection. A secret embedded in a normal source file can still be read into memory; never send snapshot content to a hosted model without a separate redaction and consent decision.
- `.gitignore` patterns are not interpreted by `snapshot_repository`. Git-revision snapshots (Stage 36) avoid the need by reading only commit-tree paths. Add that only with explicit, deterministic semantics and tests for negation, nested files, and directory patterns.
- Symlinks are skipped, including links that remain inside the repository. Supporting internal links would require a documented policy and cycle/containment tests.
- `snapshot_repository()` reads the current workspace and is not itself tied to a Git commit. Stage 4 adds `snapshot_git_revision()` to verify the selected Git HEAD, included paths, and blob hashes before passing a snapshot to revision-aware parsing and graph construction. Neither snapshot nor graph content is persisted yet.
- The suffix allowlist is intentionally finite. Files outside it are ignored even when they contain useful text.

## Verification

The ingestion tests cover allowlisting and exclusions, deterministic ordering/digests, symlink skipping, invalid roots, per-file/total-byte bounds, included-file count, and traversal-entry bounds. The full suite currently passes with 24 tests and 9 subtests.

## Learning check with model answers

**Why hash sorted relative paths instead of absolute file paths?** Absolute paths vary between machines. Sorted relative paths give a stable identity for the selected content tree without embedding a user's checkout location.

**Why fail the whole snapshot when a limit is exceeded?** Returning a partial snapshot could make later analysis look complete while silently omitting files. A clear failure is safer and easier to retry with an explicit larger limit. The entry limit also bounds work spent on ignored or non-allowlisted files.

**Why skip a symlink that points inside the repository too?** A single rule is easier to reason about and avoids cycles, duplicate paths, and target changes during traversal. Internal-link support can be added later with tests and provenance.

**Scenario: a repository exceeds the 20 MB limit. What should happen?** The operation raises `IngestionLimitExceeded`; it should not return or persist a partial snapshot. The caller can request a documented larger limit or filter the input intentionally.

**Scenario: a source file contains a token but is named `service.py`. Is it protected?** No. The known-name exclusions are not a secret scanner. The bytes are only in memory here, but a later model or persistence boundary needs explicit data minimization and possibly redaction.

**Implementation challenge: how can a test prove repeated snapshots are deterministic?** Create a fixture with multiple files, call the snapshot function twice without changing the tree, then assert equal sorted path lists, per-file hashes, and snapshot digest. The current suite does this.
