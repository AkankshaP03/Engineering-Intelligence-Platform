# ADR 0002: One Platform with Three Connected Workflows

- **Status:** Accepted
- **Decision date:** 2026-12-08

## Context

The project includes RepoGraph AI (repository structure and code evidence), ChangeGuard AI (pull request impact analysis), and RootCause AI (incident investigation). These workflows need shared repository identity, revision-aware code evidence, and provenance, while their domain inputs and outputs differ.

## Decision

Build one Engineering Intelligence Platform with three connected workflows, not three separate projects or deployable applications.

RepoGraph is the shared code intelligence foundation. ChangeGuard consumes its revision-aware symbols and relationships to report the potential impact of a proposed change. RootCause links logs, CI, deployments, commits, and incidents to the same repositories, revisions, and code evidence.

The first end-to-end product slice will parse a repository snapshot, derive code relationships, map a pull request diff to affected symbols and related tests/APIs/docs, and produce a deterministic, evidence-linked ChangeGuard report. Add RepoGraph Q&A and RootCause incident correlation after this evidence path is proven.

Keep domain-specific operations separate inside the modular monolith. Shared evidence does not require one generic service to own every workflow.

## Alternatives considered

- **Three independent projects:** provide standalone demos but duplicate core work and fail to show a connected engineering workflow.
- **Three separate services immediately:** enable independent deployment but add distributed failure and operational overhead before boundaries or workload are known.
- **One undifferentiated module:** shares code but makes the incident, repository, and pull request responsibilities harder to understand and evaluate.

## Consequences

- The portfolio story demonstrates an integrated engineering workflow and shared evidence model.
- RepoGraph capabilities come first because both other workflows rely on code and revision context.
- ChangeGuard is the first integration slice because a PR diff is a concrete, replayable test of code relationships and impact evidence without requiring generated answers.
- RootCause follows once events can be linked reliably to repositories, commits, and deployments.
- Each workflow needs separate evaluation cases and success measures despite sharing infrastructure.
- Each milestone ends with a reviewed diff and suggested commit message. Ask before creating a local commit; the user pushes to GitHub manually.
