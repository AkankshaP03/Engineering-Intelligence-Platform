# ADR 0001: Start with a Modular Monolith

- **Status:** Accepted
- **Decision date:** 2026-12-08

## Context

The platform combines three connected workflows, but their evidence model and operational needs are still being established. Separate services, queues, vector stores, and graph infrastructure would add deployment and debugging cost before we have measured workloads.

## Decision

Start with one deployable application organized into clear modules. Share repository/revision identity, ingestion, parsing, evidence provenance, retrieval, and authorization. Keep RepoGraph, ChangeGuard, and RootCause workflows independently understandable inside the application.

## Alternatives considered

- **Microservices:** allow independent deployment and scaling, but introduce network contracts and distributed failure modes too early.
- **Three separate applications:** allow isolated prototypes, but duplicate repository identity, ingestion, evidence, retrieval, and authorization.
- **One undifferentiated module:** shares code but obscures shared versus workflow-specific responsibilities.

## Consequences

- We can deliver and debug an end-to-end workflow with fewer moving parts.
- Module boundaries and service contracts must be maintained so extraction remains possible if future scale requires it.
- Scaling limits are acceptable initially and should be measured before adding distributed services.
- This decision does not select a vector database, task queue, graph database, LLM vendor, or deployment platform.
