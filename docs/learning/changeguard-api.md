# ChangeGuard Impact API — Stages 12, 20–35

## Concept

The offline ChangeGuard service already compares two revision-bound graphs. Stage 12 exposes that capability through an authenticated API and loads the graphs from Stage 11 persistence.

```text
POST /repositories/{repository_id}/change-impact
{ "base_commit_sha": "...", "head_commit_sha": "..." }

Bearer token
  → owner-scoped repository
  → both full, registered revisions
  → both owner-scoped graph artifacts
  → compare_graphs(base, head)
  → bounded file change set and separate static impact evidence
```

The API does not receive source paths or execute repository code. It does not re-index either revision. Both graph artifacts must already exist.

## Report contract

The response contains:

- The repository ID, base/head commit SHAs, and snapshot digests for the exact graphs compared.
- Total counts plus bounded lists of changed files, changed Python modules/symbols, importer, test, route, and documentation evidence.
- Changed file and symbol digests and base/head line ranges where available.
- Importer path/line and the revision side (`base` or `head`).
- `evidence_scope: static_graph_evidence` to clarify that the combined report is based on static graph evidence.

Stage 15 broadens the response-level label to `static_graph_evidence` as the report adds direct static test-call evidence. Stage 16 adds one-intermediate-function test-call paths; the result lists retain separate evidence-scope labels.
- `truncated` when any returned list exceeds the configured request limit; `limit` defaults to 100 and is bounded from 1 to 200.

Malformed or abbreviated SHAs return 422. An unknown or unowned repository/revision, or a missing graph for either revision, returns 404. Same-repository identity comes from the route and scoped database lookups.

## Evidence boundary

Changed symbols are matched by path, qualified name, and kind. The comparison uses a complete allowlisted file manifest for file changes, AST digests for symbol changes, and parsed graph facts for impact signals. Static import declarations that target changed modules are shown from both base and head graphs. Test, API, and documentation candidates remain separate from direct file changes. These relationships do not prove runtime calls, usage, or causal impact. The local API accepts base/head SHAs but does not ingest GitHub PR metadata, post review comments, or handle webhooks. It does not use an LLM or assign a risk probability.

## Response bounds and access control

Every request requires bearer authentication. Both revision records and both graph artifacts are fetched through repository-owner scoped persistence queries. The report returns repository metadata only to its owner. Each evidence list is capped at 200 entries, while total counts remain available to indicate omitted items. For example, `import_impact_count=480`, 100 returned entries, and `truncated=true` means the client must request a larger allowed limit or a future pagination contract to inspect remaining evidence.

The graphs are stored as JSON, so each comparison loads and deserializes both full artifacts before result lists are clipped. Response bounds do not bound database read/compare work. The endpoint is synchronous; keep it loopback-only while auth is incomplete and measure representative graph sizes before adding jobs or normalizing storage.

## Stage 12 verification (historical)

Two API integration tests cover a complete base/head workflow, changed modules/symbols, import evidence from both revisions, bounded output, cross-owner rejection, full-SHA validation, and missing graph behavior. The first full-suite run caught an undefined response-model reference; the mapping was corrected and the targeted tests then passed. Final verification: 71 tests and 9 subtests passed, with no remaining failures.

The current implementation also persists and returns the metadata-only file change set. Current full regression verification: 84 tests and 25 subtests passed; `git diff --check` passed.

## Model answers

**Why does ChangeGuard need two graph artifacts?** A change is a relation between a base and a proposed head. Looking at both graphs preserves relationships that were removed by the head revision and relationships introduced by it.

**Why require both revisions and graphs to be registered?** It keeps evidence attached to an owned repository history and prevents mixing arbitrary or cross-owner graph data.

**What does an importer edge prove?** Only that the parsed source contains a static import that resolves to a changed module in that revision. It is not runtime-call evidence.

**Why return counts and `truncated` alongside bounded lists?** Clients can distinguish a complete small report from a clipped large report without the API returning an unbounded payload.

**What would be needed to claim test impact?** Add typed test-to-symbol relationships or a documented heuristic, evaluate it on labeled repositories/PRs, and present those results separately from import facts.

**When should the storage format change?** Measure graph payload sizes and query latency first. If deserializing complete artifacts dominates comparison, evaluate normalized relational tables or another graph representation on the same workload.


## Stage 19 response field

The report now includes `test_call_two_hop_candidates` and `test_call_two_hop_candidate_count`. Each candidate identifies both intermediate modules and symbols, the changed module and symbol, and base/head import and call line numbers for the test and each intermediate. Its evidence scope is `two_hop_static_test_call_path`. The list uses the endpoint's existing response limit and contributes to the `truncated` flag. This is static evidence, not test execution or coverage.


## Stages 20–27: API and documentation evidence

The response now also contains `api_candidates` and `documentation_candidates`, each with a total count, evidence label, and the endpoint's existing result limit. API candidates link a changed handler to recognized literal route decorators, with method/path and base/head route and handler lines. Documentation candidates link a changed symbol to qualified or globally unique names in Markdown/RST inline code spans, with base/head reference lines. Both fields are loaded through owner-scoped persisted graph artifacts. The added route and documentation graph facts are optional when decoding older JSON rows.

The scope is syntactic. It does not verify that a decorator belongs to FastAPI/Starlette or that a route registers at runtime; it skips dynamic path/method expressions and does not resolve `include_router` prefixes. Documentation prose, docstrings, generated OpenAPI pages, and ambiguous short names are not matched. Response list limits do not cap graph deserialization or comparison work.

## Stages 28–35: PR-shaped revision change set

Each new graph stores only an allowlisted file's path, size, and SHA-256 digest; it does not store file bytes. Comparing those manifests reports additions, removals, modifications, and unambiguous exact-content renames, including non-Python files. Ambiguous identical copies and moves with edited content remain add/remove entries. Old graph artifacts still load; for them only already-known Python module files can be inferred.

The `changed_files` response list has the same 1–200 bound as other evidence lists, with `changed_file_count` and the shared `truncated` flag. Five synthetic revision-pair cases now check modified, added, and removed routes, dynamic-route rejection, documentation ambiguity/plain prose, and unrelated changes. The API and documentation signals each measure TP=3, FP=0, FN=0 in that fixture (P/R/F1=1.00); this remains a small synthetic correctness check, not representative performance.

See [the revision change-set guide](changeguard-pr-change-set.md) for matching rules, trade-offs, and learning answers.
