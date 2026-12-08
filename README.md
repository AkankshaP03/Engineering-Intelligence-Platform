# Engineering Intelligence Platform

An incremental portfolio project exploring shared engineering intelligence for codebase understanding, incident investigation, and change impact analysis.

## One platform, three workflows

The product is one integrated Engineering Intelligence Platform, not three separate applications. It shares repository/revision identity, code evidence, relationships, retrieval, and provenance. The named capabilities are workflows over that foundation:

- **RepoGraph AI — shared code intelligence:** repository structure, source-grounded questions, and dependency/impact evidence.
- **ChangeGuard AI — change workflow:** pull request impact analysis across symbols, callers, APIs, tests, and documentation, using RepoGraph evidence.
- **RootCause AI — incident workflow:** evidence-backed investigation across logs, CI, deployments, commits, and incidents, linked to the same repository and revision records.

These are project goals. Application code and user-facing capabilities have not been implemented yet.

## Architecture direction

The approved starting direction is a modular monolith with a shared, revision-aware evidence foundation. RepoGraph is the code intelligence substrate; ChangeGuard and RootCause are workflows that consume and extend its evidence. The first end-to-end slice should connect a repository snapshot and code relationships to a pull request impact report. Additional retrieval infrastructure, queues, databases, and integrations will be selected based on measured needs.

See [architecture overview](docs/architecture/overview.md), [ADR 0001](docs/adr/0001-modular-monolith.md), and the [learning roadmap](docs/roadmap.md).

## Development status

Current milestone: project setup and architecture documentation. The initial product slice is RepoGraph-backed ChangeGuard impact analysis, followed by RepoGraph Q&A and RootCause incident correlation.

Setup instructions will be added when an executable application exists. The reference repository is used for study only and is not part of this project. At each completed milestone, the diff and a suggested commit message will be provided. Ask before creating a local commit; the user pushes to GitHub manually.
