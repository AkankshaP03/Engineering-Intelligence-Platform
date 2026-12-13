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
- Bearer-token authentication for repository/revision endpoints with per-principal ownership checks; missing token configuration fails closed.
- An authenticated RepoGraph endpoint that verifies a registered commit against a server-managed local checkout, parses Python, builds its import graph, persists the revision-bound graph metadata, and returns a bounded summary. An owner-scoped `GET` endpoint reads the saved graph summary.
- An owner-scoped ChangeGuard endpoint that compares two persisted revision graphs and returns a bounded full file change set (including non-Python files and conservative exact-content renames), changed symbols, static-import, test, API-route, and documentation-reference evidence.
- SQLAlchemy persistence, with idempotent revision creation keyed by repository and full commit hash.
- Alembic migrations for repository/revision metadata, ownership, and revision-bound graph artifacts.
- Safe local repository snapshots with sorted relative paths, SHA-256 identities, symlink skipping, allowlisted file types, and explicit resource limits.
- Python AST parsing for `.py` and `.pyi` snapshot files, including modules, classes, functions, imports, source lines, and per-file syntax diagnostics.
- Commit-bound snapshots that verify the selected Git HEAD, source paths, and blob hashes; revision-scoped Python module graphs with resolved, missing, ambiguous, and invalid-relative import statuses.
- An offline ChangeGuard comparison that reports added, removed, or modified modules and symbols, with static importer evidence from both base and head revisions.
- A local BM25 baseline over commit-bound snapshots, returning ranked file/line chunks and retrieval metrics over a small labeled fixture dataset.
- A source-grounded Q&A context builder with bounded evidence, `[S#]` citations, explicit provider interface, and citation-reference validation. No model provider is configured.
- Source-neutral RootCause event records and deterministic incident timelines correlating same-repository operational evidence by time and marking exact revision matches.
- An in-memory RootCause investigation baseline that ranks earlier same-repository incidents by transparent lexical overlap and lists pre-incident deployment candidates with supporting event IDs.
- Integration tests using isolated SQLite databases.

Not implemented yet: authorization for background workers, retrieval, caches, MCP, and integrations; runtime call graphs and static call paths beyond two imported-function intermediaries; comprehensive test-impact analysis; GitHub PR ingestion and webhook/authentication integration; dynamic API registration and broad prose/generated documentation impact; dense/hybrid retrieval; reranking; a model provider; vendor-specific log/CI/deployment ingestion; historical incident persistence/retrieval; causal root-cause analysis; or deployment. Revision, graph, and ChangeGuard operations enforce repository ownership. Graph artifacts are JSON metadata keyed by repository and commit. They store path, size, and SHA-256 for included files plus parsed graph facts, but never file bytes. ChangeGuard evidence remains static: it does not establish execution, coverage, general runtime callers, or causality. The expanded synthetic nine-test corpus across three repositories yields combined direct-call/one-hop/two-hop P/R of 1.00/1.00 after local function binding filtering; Stage 17 metrics remain an asserted historical baseline. A separate five-case API/docs fixture covers modified/added/removed routes and ambiguity/dynamic/unrelated negatives; its aggregate P/R is 1.00/1.00 per signal, but remains synthetic and small. These figures are not representative performance results or proof of test execution/coverage. Analysis is synchronous and must remain loopback-only. Source bytes, transient BM25 chunks, Q&A contexts, and incident events are not persisted. Similar-incident ranking is a lexical heuristic; deployment hypotheses are candidate leads, not causal conclusions. Citation validation checks source IDs, not whether a source entails each answer claim. Keep the API bound to loopback until every applicable access boundary is protected.

## Requirements and local setup

Use Python 3.14.7 (recorded in `.python-version`). Create an isolated environment and install the pinned packages:

    python3.14 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt

The default database is a local SQLite file. Set `DATABASE_URL` to a PostgreSQL URL when using PostgreSQL. Apply schema migrations with:

    PYTHONPATH=src .venv/bin/alembic upgrade head

Configure `EIP_API_TOKENS` as a JSON object mapping high-entropy bearer tokens (at least 32 characters) to principal UUIDs before using repository/revision endpoints. Generate tokens locally (for example, with Python's `secrets.token_urlsafe(48)`) and keep this setting out of source control and logs. With no token configured, protected routes return `503`; an invalid or missing token returns `401`. Existing repositories receive a nullable owner during migration and remain inaccessible through the API until explicitly assigned to a principal.

To use the graph analysis endpoint, set `EIP_REPOSITORY_CHECKOUT_ROOT` to a trusted local directory. Place each checkout under a child directory named for its repository UUID, for example `<checkout-root>/<repository-uuid>`. Register the checkout's full commit SHA as a revision before calling `POST /repositories/{repository_id}/revisions/{commit_sha}/graph`. The endpoint does not accept a filesystem path from the caller; it checks ownership, verifies the checkout HEAD and included file bytes against the registered commit, persists extracted graph metadata, and returns counts and a snapshot digest. `GET` on the same path returns the persisted summary for the caller's owned revision without accessing the checkout. Source bytes are not persisted.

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

The shared domain, repository/revision API and persistence, bounded snapshot ingestion, Python AST parser, revision-aware import graph, persisted revision graph metadata and file manifests, offline and API-backed ChangeGuard comparison, module/symbol imports, direct test-call, one- and two-intermediate-function test-call-path candidates, literal route-handler impact, explicit documentation-reference impact, function-scope shadow filtering, and labeled fixtures are implemented. The nine-test ChangeGuard corpus and five-case API/docs fixture are synthetic and do not establish coverage or representative performance. The local API accepts base/head revisions and returns a PR-shaped change report; hosted GitHub PR ingestion, review comments, and webhooks remain unimplemented. Paths requiring more than two call intermediaries and dynamic/runtime calls remain outside scope. The system does not identify runtime callers generally or comprehensively identify affected tests, APIs, or documentation. Retrieval is validated on a small synthetic labeled fixture, not representative repositories. Q&A has no configured model provider; RootCause has no vendor ingestion or causal analysis.

The reference repository is for study and comparison only; it is not this project's codebase.
