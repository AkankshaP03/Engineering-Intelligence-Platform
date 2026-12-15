# Revision-Aware Import Graph: Stage 4

## What this stage builds

Parsed symbols and imports only become useful engineering evidence when we know which repository commit they describe. This stage verifies that the selected checkout is the requested full Git revision, carries repository/revision/snapshot identity through parsing, and resolves local Python imports into a small module graph.

Flow:

```text
Repository + Revision + checkout root
  → verify Git root and HEAD
  → read commit tree metadata (paths and blob IDs)
  → snapshot allowlisted files and compare paths/blob hashes
  → parse snapshot while carrying repository/revision identity
  → build revision-scoped module nodes and import edges
```

The Git calls are fixed metadata reads with no shell, stdout bounded to 32 MB, and a timeout. Source files, hooks, and Git filters are not executed. The snapshot operation rejects a missing or replaced tracked file, changed included bytes, or a checkout at another HEAD instead of attaching the wrong revision label. Since Stage 36 it reads only paths listed in the commit tree, so untracked and ignored files are skipped rather than rejected.

The association between a `Repository` UUID and a local checkout is selected by the caller; the current Repository record has no remote URL to verify that mapping. The commit and included file bytes are verified locally, but remote repository ownership is not.

## Graph model

- A graph is scoped to one repository UUID, full commit SHA, and snapshot digest.
- A module node contains its root-relative path, Python module name, source range, and parsed class/function symbols.
- An import edge records its source path and line, lexical scope, original module expression and relative level, requested module, imported names/aliases, target path when uniquely resolved, and a resolution status.
- Statuses are `resolved`, `not_in_snapshot`, `ambiguous`, and `invalid_relative_import`. External and standard-library modules are `not_in_snapshot`; this graph does not attempt package installation or environment introspection.
- Duplicate module names remain ambiguous. The resolver does not guess which file an import means.
- Parser diagnostics are carried into the graph rather than hidden.

## Important boundary

The Git commit tree is authoritative for the selected allowlisted paths. The verifier hashes working-tree bytes using Git's blob-object format and checks them against the tree. This fails closed if line-ending or other checkout filters transform included file bytes; it never invokes a filter to make a match. The snapshot still excludes unsupported suffixes, so it does not assert that every file in the commit was indexed. `.gitignore` is not interpreted. Concurrent filesystem mutation remains outside the local prototype's security guarantees.

The graph exists in memory only. It does not create database rows, call APIs, or add call edges. Import edges are static parser evidence; they do not prove runtime execution or that an imported name is used.

## Verification

Git-backed fixtures cover SHA-1 and SHA-256 commits, repository/revision identity propagation, metadata-output limits, changed and untracked files, mismatched HEAD, absolute and relative local imports, aliases, imports absent from the snapshot, duplicate module names, invalid relative imports, and rejection of unbound/cross-revision parse results. Current full suite: 36 tests and 9 subtests pass.

## Learning check with model answers

**Why bind the snapshot before creating graph edges?** Otherwise two commits can contribute facts to the same graph, making impact paths and citations refer to an unclear code version. Repository ID, commit SHA, and snapshot digest give each graph a clear evidence scope.

**Why compare Git blob hashes instead of trusting `HEAD` alone?** A checkout can have modified or untracked source even when its Git metadata points at the intended commit. Checking both the included file set and each file's blob hash catches those mismatches.

**Why keep unresolved and ambiguous edges instead of choosing the closest module?** A false dependency path can mislead impact analysis. Explicit statuses preserve what the parser observed while showing what could not be established.

**Scenario: a package imports a standard-library module that is not present in the repository. What does the graph say?** It records the import with `not_in_snapshot`. It does not treat that as a parser error or attempt to inspect the current Python environment.

**Scenario: `name.py` and `name/__init__.py` both map to `name`. What does `import name` resolve to?** The graph marks it `ambiguous` and leaves `target_path` empty; resolution needs more context than this first pass has.

**Implementation challenge: how can we prove a graph cannot mix revisions?** Build a graph from a parsed commit-bound snapshot, then attempt to build it with another `Revision` or with an unbound directory snapshot. Both operations must fail before returning graph nodes or edges. The current integration tests cover these cases.
