# Revision Graph Persistence — Stage 11

## Concept and contract

Stage 10 could build a graph for an owned, registered revision but discarded it at the end of the request. Stage 11 stores that derived graph artifact so it can be read later without accessing the checkout again.

```text
POST graph
  → authenticate and authorize owner/revision
  → verify checkout against registered commit
  → parse and build graph
  → upsert graph artifact in one transaction

GET graph
  → authenticate
  → query by repository UUID + commit SHA + owner
  → deserialize graph artifact
  → return bounded summary
```

The row key is `(repository_id, commit_sha)`, with a composite foreign key to the revision row. That makes it impossible for an index row to refer to a revision that is not registered. Re-indexing the same revision replaces the existing artifact instead of creating another row. The POST remains synchronous; the GET does not need the checkout.

## What is stored

`graph_indexes` stores:

- The snapshot SHA-256 digest and indexing timestamp.
- Module paths/names, source digests, and line ranges.
- Parsed symbol names, kinds, source ranges, async flags, and AST digests.
- Import edges, requested module names, target paths, and resolution status.
- Parse diagnostic paths, locations, and messages.

It does **not** store source bytes. Repository names and source paths/symbol names can still be sensitive metadata, so owner scope and local data handling remain important.

The artifact uses a database JSON column for this first slice. `save_code_graph` validates ownership of the registered revision before serializing; `get_code_graph` joins through the parent repository and filters by owner. The artifact has a 32 MB serialized-size limit. The database key, ownership query, and API route are separate checks that keep data tied to the right repository and revision.

## Why JSON first, and what it costs

One JSON artifact makes the current graph structure easy to store and reload without prematurely creating separate node, symbol, edge, and diagnostic tables. It works with SQLite and PostgreSQL JSON columns and keeps the migration small. The trade-off is that selective queries (for example, “find all importers of this symbol”) must currently load and deserialize the whole graph. If query patterns or graph size justify it, we can normalize nodes and edges into relational tables or choose a graph store based on measurements.

This is a reversible trial choice, not a claim that JSON is the final graph schema. The proposed decision is recorded in `docs/adr/0003-json-graph-artifact.md`.

## API behavior and failure cases

- `POST /repositories/{repository_id}/revisions/{commit_sha}/graph` validates and rebuilds the graph, then upserts it.
- `GET` on the same path returns the stored graph summary only to the owning principal.
- Unknown repositories, revisions, or unauthorized graph rows return 404.
- Graph metadata exceeding 32 MB is rejected with 413.
- A database foreign key ties artifacts to registered revisions; deleting a revision cascades to its graph artifact where the database enforces the declared constraint.
- Source bytes remain transient within the synchronous analysis request and are not put in the JSON column.

## Verification

Three persistence tests cover typed round-trip, owner-scoped read/write, and idempotent replacement. The API integration test also verifies the graph can be read after constructing a new app instance, a repeated POST keeps one row, source text is absent, and another principal receives 404. The complete suite passes with 69 tests and 9 subtests.

Alembic was upgraded from `0002_repository_ownership` against a SQLite database already containing a repository and revision. The data remained present, `graph_indexes` was created, and the migrated schema successfully stored and loaded a graph artifact. `git diff --check` also passed.

## Model answers

**Why does the key include repository ID and commit SHA?** A commit identifier is meaningful in repository context, and the composite key prevents duplicate graph artifacts for the same revision while permitting the same SHA to appear in another repository.

**Why verify owner scope in both API and persistence?** The API check defines an HTTP response; the persistence predicate protects the data boundary if a new route is implemented incorrectly.

**Why is re-indexing an upsert?** It makes retry behavior deterministic and prevents duplicate rows. If the checked-out bytes differ from the registered commit, verification fails before persistence.

**Why not make one table per symbol and edge yet?** We have not measured query patterns or graph sizes. JSON is a small reversible starting point; selective graph queries will be less efficient until we normalize or index fields.

**What is the privacy trade-off?** Source bytes are excluded, but graph metadata still reveals file paths, symbols, dependencies, and diagnostics. It remains owner-scoped and local to the configured database.

**What should be evaluated next?** Measure JSON artifact size and read/write latency on representative repositories, then compare whole-artifact JSON loads with normalized relational queries using the same fixtures.
