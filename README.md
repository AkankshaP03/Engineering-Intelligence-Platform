# Engineering Intelligence Platform

An incremental portfolio project for one integrated engineering intelligence product with three connected workflows.

## Product workflows

- **RepoGraph AI — shared code intelligence:** repository structure, source-grounded questions, and dependency/impact evidence.
- **ChangeGuard AI — change impact:** pull request analysis across changed symbols, callers, APIs, tests, and documentation.
- **RootCause AI — incident investigation:** evidence-backed analysis across logs, CI, deployments, commits, and incidents.

These workflows share repository/revision identity, code evidence, relationships, and provenance. They are not separate applications.

## Current implementation

Implemented:

- Immutable Repository and Revision domain records.
- Generated repository UUIDs and validation for names.
- Full Git SHA-1 and SHA-256 revision identifier validation.
- Timezone-aware timestamps.
- Standard-library unit tests for the domain invariants.

Not implemented yet: HTTP API, persistence, repository ingestion, parsers, code graph, retrieval, LLM integration, PR analysis, incident ingestion, authentication, and deployment.

## Run the current tests

Python 3.9 or newer is needed for the current standard-library code.

    PYTHONPATH=src python3 -m unittest discover -s tests -v

No third-party dependencies are required for the current domain model and tests.

## Architecture direction

The approved direction is a modular monolith with RepoGraph as the shared code intelligence foundation. ChangeGuard is the first integrated workflow; RootCause follows once code and revision evidence can be connected reliably.

See the [architecture overview](docs/architecture/overview.md), [ADRs](docs/adr/), and [learning roadmap](docs/roadmap.md).

## Development status

The current work is the shared repository/revision domain foundation. The first end-to-end product slice is a deterministic ChangeGuard report that maps a pull request diff to affected code and tests using RepoGraph evidence.

The reference repository is for study and comparison only; it is not this project's codebase.
