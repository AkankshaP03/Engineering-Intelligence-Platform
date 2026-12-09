# Architecture Overview

## Product model

Engineering Intelligence Platform is one product with three related workflows:

- **RepoGraph AI** supplies shared code intelligence: repository structure, symbols, relationships, source-grounded answers, and impact evidence.
- **ChangeGuard AI** analyzes a proposed change using RepoGraph evidence to identify potentially affected callers, APIs, tests, and documentation.
- **RootCause AI** connects logs, stack traces, CI/deployment events, commits, and incident records to the same repository and revision evidence.

Share the core evidence model and infrastructure. Keep pull request impact analysis and incident timeline/hypothesis logic in their respective workflows.

## Shared evidence foundation

The initial domain model starts with:

- **Repository:** a logical codebase tracked by the platform.
- **Revision:** an immutable Git commit associated with one repository.
- **File and symbol:** parsed source elements with paths and source ranges.
- **Relationship:** a typed connection such as imports, calls, tests, routes, or ownership.
- **Evidence reference:** provenance pointing to a repository revision and source location.
- **Event/change/finding:** domain records added as RootCause and ChangeGuard are implemented.

Each fact should be traceable to its revision and source. Parser-derived facts, heuristics, runtime observations, and generated hypotheses must remain distinguishable.

## Initial component flow

1. Ingest a repository snapshot and parse it.
2. Build revision-aware RepoGraph code evidence.
3. Feed that evidence and a pull request diff into ChangeGuard.
4. Report affected code and tests with source locations and provenance.
5. Link operational events to the same revisions in the later RootCause workflow.

## Deployment shape

Start with a **modular monolith**: one deployable application with explicit shared-core and workflow boundaries. This keeps development and debugging manageable while the evidence model is changing.

Defer microservices, a dedicated graph database, external vector infrastructure, distributed workers, and Kubernetes until workload or deployment evidence justifies their operational cost. Begin with relational records and simple graph traversal. Evaluate retrieval infrastructure after a reproducible baseline exists.

## First integrated product slice

Build a deterministic ChangeGuard report over a parsed repository snapshot:

1. Identify the base and target repository revisions.
2. Parse the target source and record symbols and relationships.
3. Map changed files/lines to changed symbols.
4. Traverse relevant relationships to find potential callers and related APIs/tests/docs.
5. Return affected items with revision, source location, relationship type, and confidence/provenance.

This validates the shared RepoGraph foundation and ChangeGuard workflow without requiring an LLM. Add RepoGraph Q&A and RootCause event correlation after this evidence path works.

## Current implementation boundary

Implemented now: immutable Repository and Revision domain records, with validation and standard-library unit tests.

Not implemented: API, database, ingestion, parsing, graph relationships, retrieval, LLM calls, ChangeGuard, RootCause, authentication, or deployment.

## Open decisions

- First supported programming language.
- HTTP framework and API contract.
- Persistence schema and migration tool.
- Parser strategy and relationship confidence model.
- Retrieval/vector-store choice after baseline measurement.
- Local or hosted model adapter.
- Background processing after indexing latency is measured.
