# Change Impact Report: Stage 5

## What this stage builds

This stage compares two revision-scoped Python graphs from one repository and reports changed files, changed symbols, and import statements that point to changed files. It is a deterministic ChangeGuard foundation; it does not yet load GitHub pull requests or infer runtime callers.

```text
base commit → verified snapshot → parsed graph ─┐
                                               ├→ compare → impact report
head commit → verified snapshot → parsed graph ─┘
```

## Change identity

- Module changes use SHA-256 over the exact source bytes. Added, removed, and modified module records include before/after hashes.
- Symbol identity is `(relative path, qualified name, kind)`. A symbol's digest is SHA-256 over its Python AST without source-location attributes. Changes to executable syntax classify as modified; whitespace-only edits do not. Module digests still show that the file bytes changed.
- The report carries full base and head commit SHAs and source lines for the symbol and import evidence.

The report does not retain source text. An AST digest is a structural comparison aid, not a stable identifier across renames or moves. A renamed symbol appears as a removal and an addition. Module level statements without class/function declarations appear only in the module change record.

## Importer evidence

For every changed module path, the analyzer searches resolved import edges in both graphs. Each result says whether the import appeared in `base` or `head`, and records the importer path, import line, changed target path, and requested module. This preserves cases where a dependency was removed in the head revision.

An import statement is static evidence. It does not prove that code calls or uses the imported symbol at runtime. This first slice finds importers of a changed module; it cannot yet find callers of a changed function or affected tests, APIs, or documentation.

## Boundaries and failure handling

- Both graphs must identify the same repository and each must carry a commit SHA.
- The comparison is in memory; it does not persist reports or modify either checkout.
- Results are sorted deterministically for review and tests.
- Duplicate symbol keys in a module are not a supported stable identity case; nested and qualified symbols are represented by the parser's qualified names.
- GitHub API integration, call graph construction, and confidence/risk scoring are future work.

## Verification

Git-backed fixtures cover a function body change, import evidence from both revisions, an importer removed in the head, symbol add/remove, formatting-only edits, and cross-repository rejection. Current full suite: 40 tests and 9 subtests pass.

## Learning check with model answers

**Why keep both module byte hashes and symbol AST hashes?** A file hash notices every source-byte change. An AST hash isolates structural symbol edits and avoids flagging formatting-only changes as symbol changes.

**Why report import statements rather than claim affected runtime callers?** Static parsing establishes that an import was declared. It does not establish that the imported name is invoked or reached at runtime.

**Why search the base graph as well as the head graph?** A dependency can be removed by the proposed change. Looking only at the head would erase evidence that the old revision contained that relationship.

**Scenario: a function body changes but its name and line range stay the same. What detects it?** Its attribute-free AST digest changes, so the symbol is reported as modified.

**Scenario: only spaces in a function signature change. What should the report say?** The module digest changes, but the symbol AST digest stays the same; the module is modified while the symbol is not.

**Implementation challenge: how could the report find tests that import a changed module?** Classify importer paths using a test-file policy or repository test configuration, retain the same revision and line evidence, and test it on a labeled fixture. Do not claim that every importer is a test.
