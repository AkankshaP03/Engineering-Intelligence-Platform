# Engineering Intelligence Platform

An incremental portfolio project for one integrated engineering intelligence product with three connected workflows.

## Product workflows

- **RepoGraph AI — shared code intelligence:** repository structure, source-grounded questions, and dependency/impact evidence.
- **ChangeGuard AI — change impact:** pull request analysis across changed symbols, callers, APIs, tests, and documentation.
- **RootCause AI — incident investigation:** evidence-backed analysis across logs, CI, deployments, commits, and incidents.

These workflows share repository/revision identity, code evidence, relationships, and provenance. They are not separate applications.

## Current implementation

Implemented:

- Immutable Repository and Revision domain records with UUID and full Git SHA validation.
- FastAPI endpoints to create/read repositories and revisions.
- SQLAlchemy persistence, with idempotent revision creation keyed by repository and full commit hash.
- An Alembic migration for the initial relational schema.
- Safe local repository snapshots with sorted relative paths, SHA-256 identities, symlink skipping, allowlisted file types, and explicit resource limits.
- Python AST parsing for `.py` and `.pyi` snapshot files, including modules, classes, functions, imports, source lines, and per-file syntax diagnostics.
- Commit-bound snapshots that verify the selected Git HEAD, source paths, and blob hashes; revision-scoped Python module graphs with resolved, missing, ambiguous, and invalid-relative import statuses.
- An offline ChangeGuard comparison that reports added, removed, or modified modules and symbols, with static importer evidence from both base and head revisions.
- A local BM25 baseline over commit-bound snapshots, returning ranked file/line chunks and retrieval metrics over a small labeled fixture dataset.
- A source-grounded Q&A context builder with bounded evidence, `[S#]` citations, explicit provider interface, and citation-reference validation. No model provider is configured.
- Source-neutral RootCause event records and deterministic incident timelines correlating same-repository operational evidence by time and marking exact revision matches.
- An in-memory RootCause investigation baseline that ranks earlier same-repository incidents by transparent lexical overlap and lists pre-incident deployment candidates with supporting event IDs.
- Integration tests using isolated SQLite databases.

Not implemented yet: authentication/authorization, graph persistence, call relationships, GitHub PR integration, dense/hybrid retrieval, reranking, a model provider, vendor-specific log/CI/deployment ingestion, historical incident persistence/retrieval, causal root-cause analysis, or deployment. Snapshot ingestion, parsing, import graph construction, impact comparison, BM25 search, answer context assembly, and RootCause investigation are in-process operations and do not persist source or graph data. Similar-incident ranking is a lexical heuristic; deployment hypotheses are candidate leads, not causal conclusions. Citation validation checks source IDs, not whether a source entails each answer claim. The API is a local development API and must not be exposed to a network before access control is added.

## Requirements and local setup

Use Python 3.14.7 (recorded in `.python-version`). Create an isolated environment and install the pinned packages:

    python3.14 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt

The default database is a local SQLite file. Set `DATABASE_URL` to a PostgreSQL URL when using PostgreSQL. Apply schema migrations with:

    PYTHONPATH=src .venv/bin/alembic upgrade head

Run the API bound to loopback only:

    PYTHONPATH=src .venv/bin/uvicorn engineering_intelligence.api.app:app --host 127.0.0.1 --port 8000

Interactive API documentation is available at `http://127.0.0.1:8000/docs` while the local server is running.

## Run checks

    PYTHONPATH=src .venv/bin/python -m pytest -q

The API/persistence tests use SQLite in memory and do not require a running PostgreSQL server.
The ingestion tests use temporary fixture directories and do not read the reference repository.

## Architecture direction

The approved direction is a modular monolith with RepoGraph as the shared code intelligence foundation. ChangeGuard is the first integrated workflow; RootCause follows once code and revision evidence can be connected reliably.

See the [architecture overview](docs/architecture/overview.md), [ADRs](docs/adr/), and [learning roadmap](docs/roadmap.md).

## Development status

The shared domain, repository/revision API and persistence, bounded snapshot ingestion, Python AST parser, revision-aware import graph, offline ChangeGuard report, BM25 retrieval baseline, source-grounded Q&A context/citation layer, RootCause timeline, and heuristic historical incident/deployment investigation slice are implemented. Retrieval is validated on a small synthetic labeled fixture, not representative repositories. Q&A has no configured model provider; RootCause has no vendor ingestion, persistence, or causal conclusion generation.

The reference repository is for study and comparison only; it is not this project's codebase.
