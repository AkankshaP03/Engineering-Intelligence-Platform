# ADR 0003: Store revision-bound graphs as JSON artifacts initially

- **Status:** Proposed; trial implementation in Stage 11
- **Date:** 2026-12-10
- **Decision owners:** Project owner

## Context

The RepoGraph analysis endpoint builds a typed graph for one repository revision. Later API requests need to read that graph without repeating local checkout analysis. The graph currently has modules, parsed symbols, import edges, and diagnostics. There is not yet a selective graph-query endpoint or measured query workload.

## Proposal

Store one JSON graph artifact in a relational `graph_indexes` row keyed by `(repository_id, commit_sha)`. Use a composite foreign key to the registered revision. Require repository ownership on both persistence writes and reads. Re-indexing the same revision replaces its single artifact. Persist extracted metadata only; do not persist source bytes.

## Rationale

- Keeps the first durable graph slice bounded and easy to revise.
- Preserves the existing immutable repository/revision identity.
- Works with the current SQLite development database and configured PostgreSQL backend.
- Avoids choosing a graph database or designing many tables before query patterns are known.

## Consequences and trade-offs

- Reads deserialize the whole graph; selective symbol/edge queries are inefficient.
- JSON payload shape changes may require versioning or rebuilds in a future migration.
- Source paths, symbol names, dependency edges, and diagnostics remain sensitive metadata even though source bytes are excluded.
- A 32 MB serialized graph limit bounds one write; analysis remains synchronous and local.
- The artifact is durable in the relational database but is not a vector index or optimized graph database.

## Revisit when

Representative graph size and query-latency measurements show that whole-artifact JSON reads are too slow or too large, or when query requirements need selective lookups by symbol, path, or edge. At that point compare normalized relational tables with a graph store using the same evaluation workload.
