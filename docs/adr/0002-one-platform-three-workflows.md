# ADR 0002: One Platform with Three Connected Workflows

- **Status:** Accepted
- **Decision date:** 2026-12-08

## Context

The project includes RepoGraph AI (repository structure and code evidence), ChangeGuard AI (pull request impact analysis), and RootCause AI (incident investigation). These capabilities need shared repository identity, revision-aware code evidence, and provenance, while their domain workflows have different inputs and outputs.

## Decision

Build one Engineering Intelligence Platform with three connected workflows, not three separate projects or deployable applications.

RepoGraph is the shared code intelligence foundation. ChangeGuard consumes its revision-aware symbols and relationships to report the potential impact of a proposed change. RootCause connects logs, CI, deployments, commits, and incidents to the same repository and revision evidence.

The first end-to-end product slice will parse a repository snapshot, derive code relationships, map a pull request diff to affected symbols and tests/APIs/docs, and produce a deterministic, evidence-linked ChangeGuard report. Add RepoGraph Q&A and RootCause incident correlation after this evidence path is proven.

Keep domain-specific operations separate inside the modular monolith. Shared evidence does not mean one generic service must own every workflow.

## Alternatives considered

- **Three independent projects:** clearer standalone demos, but duplicate ingestion, repository/revision identity, evidence storage, and retrieval work. The result would not demonstrate a connected engineering workflow.
- **Three separate services immediately:** permits independent deployment, but adds distributed failure and operational overhead before workloads or boundaries are known.
- **One undifferentiated module:** shares code but obscures the different incident, repository, and pull request responsibilities.

## Consequences

- The portfolio story demonstrates an integrated engineering workflow and shared evidence model.
- RepoGraph capabilities are built first because both other workflows rely on code and revision context.
- ChangeGuard is the first integration slice because a PR diff provides a concrete, replayable way to validate code relationships and impact evidence without requiring generated answers.
- RootCause follows once events can be linked reliably to repositories, commits, and deployments.
- Each workflow needs separate evaluation cases and success measures even though infrastructure and evidence records are shared.
- Each milestone ends with a reviewed diff and suggested commit message. Ask for approval before creating a local commit; the user pushes to GitHub manually.
