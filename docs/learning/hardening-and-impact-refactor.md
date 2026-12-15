# Stage 36: Ingestion and parser hardening, ChangeGuard internal refactor

## Why this stage exists

An engineering review found two defects that would block the next roadmap step, evaluating ChangeGuard on real repositories:

1. **A real checkout failed revision verification.** The snapshot walked the working directory and required its allowlisted file set to equal the commit tree. Any ignored file with an allowlisted suffix (for example `.pytest_cache/README.md`, `*.egg-info/SOURCES.txt`, `coverage.xml`) made analysis return `409`. Running the target repository's tests once was enough.
2. **One deeply nested Python file aborted analysis of the whole snapshot.** About 1,000 chained `+` operands create a deep AST. The recursive visitors and the `ast.dump` symbol fingerprint raised `RecursionError`, which escaped the per-file diagnostic handling and became a `500`.

The review also found maintainability and authorization-hygiene issues, which are addressed without changing reported evidence.

## What changed

| Area | Change | Behavior impact |
|---|---|---|
| Revision snapshot | `snapshot_git_revision` reads exactly the allowlisted blob paths listed by `git ls-tree` through the new `snapshot_paths`, instead of walking the directory. | Ignored and untracked files are never read and no longer cause `409`. Missing tracked files, tracked files replaced by symlinks or non-regular files, changed bytes, and a wrong `HEAD` are still rejected. |
| Git metadata calls | Run with `-c core.fsmonitor=false`. | Defense in depth: repository-local configuration cannot start a filesystem monitor command. |
| Python parser | `RecursionError` from `ast.parse`, the fact visitors, or fingerprinting becomes a `ParseDiagnostic` for that file. | Other files continue to parse, as documented. |
| Repository lookup | `get_repository` requires `owner_id`; the unscoped branch was removed. | A future caller cannot read another owner's repository by omitting the argument. |
| Graph artifacts | New writes include `schema_version: 1`. Unversioned rows read as legacy; unknown future versions raise `UnsupportedGraphSchema`, which the API reports as `409` with a re-index hint. | Shape changes now have an explicit compatibility contract. |
| SQLite | A connection hook sets `PRAGMA foreign_keys=ON`. | The composite revision foreign key and `ON DELETE CASCADE` are enforced locally and in tests, as on PostgreSQL. |
| API | Ownership, SHA validation, and graph-loading helpers; a signal table builds ChangeGuard counts, clipped lists, and `truncated`. | Response shape and status codes are unchanged. A new signal needs one table row in `app.py`. |
| ChangeGuard internals | One lookup index per revision side (resolved imports by source, unshadowed imported calls by `(path, scope)`). One depth-parameterized walker produces both the one-hop and two-hop test-call paths. One shared `is_test_module`. | Every signal stays a separate list with its own type. Outputs were checked against a golden capture: all 22 `compare_graphs` reports produced by the test suite are identical before and after. |

## Design choices and alternatives

- **Commit tree as the file list.** The alternative was interpreting `.gitignore` or asking Git for untracked files. Both still treat the working directory as the source of truth. The commit tree is the definition of the revision, and blob verification still proves every read byte belongs to it. The trade-off: a dirty checkout with extra untracked files is no longer reported. Those files were never part of the analyzed revision.
- **Diagnostic instead of raising the recursion limit.** Raising `sys.setrecursionlimit` only moves the threshold and can crash the interpreter's C stack. Converting the failure to a per-file diagnostic is bounded and visible.
- **One walker for path depths.** Separate copies for one and two intermediates had already diverged in structure. One walker with explicit evidence slots makes depth a parameter. Separate output types keep the user-facing evidence labels distinct, as required.

## Security implications

- File reads remain restricted to normalized relative paths inside the resolved checkout root, regular files only, with existing per-file, total-byte, and file-count limits.
- Recursion failures can no longer be used to make indexing fail for an otherwise valid repository.
- Repository ownership is enforced by the function signature, not caller discipline.

## Verification

- Full suite: 90 passed, 25 subtests passed, 0 failed (previous baseline 84 passed, 25 subtests).
- New tests: ignored/untracked files excluded; tracked file replaced by a symlink rejected; missing tracked file rejected; deeply nested source becomes a diagnostic while other files parse; schema version recorded and unknown versions rejected; SQLite foreign key enforced; repository lookup requires an owner.
- ChangeGuard golden comparison: identical evidence for all 22 reports after masking per-run commit SHAs.

No performance measurement was taken. The indexed path search avoids rescanning every module call per hop, but no speed-up claim is made until a representative benchmark exists.

## Learning check (model answers)

1. **Why did running `pytest` in a checkout break graph analysis before this stage?** `pytest` writes `.pytest_cache/README.md`. The working-directory walk included it as an allowlisted `.md` file, and it was absent from the commit tree, so the set comparison failed.
2. **Does reading only tree paths weaken revision verification?** No. Each read file is still hashed with Git's blob format and compared to the tree entry. A missing or replaced tracked file is rejected. Only files outside the revision are skipped.
3. **Why is a `RecursionError` a security concern and not just a bug?** A small crafted file could make indexing fail for a whole repository, which is a cheap denial of service against analysis.
4. **Why add `schema_version` when old rows already load?** Optional-field defaults only work for additive changes. A version lets the reader refuse shapes it does not understand instead of misreading them.
5. **What proves the refactor did not change ChangeGuard evidence?** The test suite's expected candidates, plus a golden capture of every report the suite produces, compared before and after the change.
