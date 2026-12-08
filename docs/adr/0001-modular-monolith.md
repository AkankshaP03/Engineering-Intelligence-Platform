# ADR 0001: Start with a Modular Monolith

- **Status:** Accepted for the initial implementation
- **Decision date:** 2026-12-08

## Context

The platform combines three connected workflows in one product: RepoGraph code intelligence, ChangeGuard change impact, and RootCause incident investigation. Their shared evidence model and operational needs are not yet proven. Separate services, queues, vector stores, and graph infrastructure would add deployment and debugging costs before the project has measured workloads.

## Decision

Start with one deployable application organized around a shared RepoGraph code intelligence foundation and distinct ChangeGuard and RootCause workflows. Share repository/revision identity, ingestion, parsing, evidence provenance, retrieval, and authorization. Build the first product slice by connecting a repository snapshot and its code relationships to a deterministic ChangeGuard pull request impact report. Add RepoGraph Q&A and RootCause incident correlation after this shared evidence path is proven.

## Alternatives considered

- **Microservices:** provide independent deployment and scaling, but introduce network contracts, distributed failure modes, and operational overhead too early.
- **Three separate applications:** allow isolated prototypes, but duplicate ingestion, evidence, retrieval, and authorization work.
- **Unstructured single module:** is initially simple but makes shared versus product-specific responsibilities harder to explain and evolve.

## Consequences

- The project can deliver and debug an end-to-end workflow with fewer moving parts.
- Module boundaries and service interfaces must be maintained so future extraction remains possible.
- Scaling limits are acceptable initially and should be measured before introducing distributed services.
- This decision does not select a vector database, task queue, graph database, LLM vendor, or deployment platform.
