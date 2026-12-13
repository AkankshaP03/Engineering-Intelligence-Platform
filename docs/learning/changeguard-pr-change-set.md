# ChangeGuard revision change sets

## What changed

The local ChangeGuard report already compares two persisted revision graphs. It now also reports every allowlisted file path that changed between those snapshots, including non-Python files. This makes documentation, configuration, and static assets visible in a PR-shaped revision comparison even when they do not create Python graph nodes.

## Data flow

1. Safe ingestion reads a bounded, sorted snapshot and computes each included file's path, size, and SHA-256 digest.
2. Parsing carries that metadata without retaining file bytes in the parsed graph record.
3. Graph persistence stores the manifest with the revision graph JSON. It remains scoped by repository owner and commit.
4. ChangeGuard compares base/head manifests and includes a bounded `changed_files` list, total count, and truncation flag in the existing response.
5. Existing symbol, test, route, and documentation evidence remains separate so a changed file is not mistaken for proof that it impacts behavior.

The API continues to accept full base and head commit SHAs. That is enough for a local, provider-neutral review flow; the system does not ingest GitHub pull request metadata or post comments.

## File change rules

- A path present only in head is `added`; only in base is `removed`.
- A path present on both sides with different digests is `modified`.
- A removed and added path with the same digest is `renamed` only when that digest has exactly one removed and one added path.
- If multiple removed/added files have identical content, the match is ambiguous and the report preserves separate `removed` and `added` records.
- A move with content edits is also represented as remove/add because exact content identity cannot establish that it is the same file.
- Unchanged paths are omitted.

An alternative is Git's similarity-based rename detection. It can identify edited renames, but its threshold can make results depend on Git's diff settings and requires direct access to the selected checkout. Exact-content pairing is simpler to reproduce from persisted revision evidence; its trade-off is conservative rename recall.

## Compatibility, bounds, and security

Older graph JSON has no file manifest. It continues to load. If either side lacks a complete manifest, ChangeGuard can infer path changes only for Python modules already present in both graphs; it cannot reconstruct historical documentation or asset paths. The old file size is unknown and returned as null rather than guessed. New records include manifest entries for the allowlisted snapshot only. The report stores no source bytes. Existing ingestion file/byte limits, graph JSON size limits, owner checks, and per-list API response bounds still apply.

## Evaluation

The five-case synthetic fixture covers a modified route, an added route, a removed route, a dynamic route that should not be inferred, and an unrelated code change. Documentation labels cover qualified names, unique short names, ambiguity, removed references, and plain prose. For the current fixture, route and documentation signals each have TP=3, FP=0, FN=0 (P/R/F1=1.00). The result confirms expected behavior for these hand-written cases only; it is not a representative accuracy estimate.

## Learning check and model answers

1. What does `changed_files` prove? **Answer:** Only that file path or digest metadata differs between two stored revision snapshots; it does not prove behavior or runtime impact.
2. When does the system call a move a rename? **Answer:** When exactly one removed and one added file share a digest. Ambiguous identical-content matches remain add/remove.
3. Why keep API/docs/test candidates separate from file changes? **Answer:** A file delta is direct revision evidence, while the other lists are static inferences with their own failure modes.
4. What can old graph records report? **Answer:** They remain readable and can infer known Python module changes, but lack non-Python manifest data.
5. Does the perfect fixture score establish performance? **Answer:** No. It measures five synthetic revision pairs. Independent repository changes and labels are still needed.
6. What should follow this local flow? **Answer:** Evaluate on independently reviewed PRs, then add a GitHub adapter only after its authorization and data-flow requirements are defined.

See also [the ChangeGuard API guide](changeguard-api.md), [evaluation corpus guide](changeguard-evaluation-corpus.md), and [roadmap](../roadmap.md).
