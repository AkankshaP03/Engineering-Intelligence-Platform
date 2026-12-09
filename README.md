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
- Integration tests using isolated SQLite databases.

Not implemented yet: authentication/authorization, parsing, code graph, retrieval, LLM integration, PR analysis, incident ingestion, or deployment. Snapshot ingestion is currently an in-process library operation: it does not persist files, honor `.gitignore`, or bind a snapshot to a Git revision. The API is a local development API and must not be exposed to a network before access control is added.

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

The current work is the shared repository/revision domain foundation. The first end-to-end product slice is a deterministic ChangeGuard report that maps a pull request diff to affected code and tests using RepoGraph evidence.

The reference repository is for study and comparison only; it is not this project's codebase.
