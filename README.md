# Engineering Intelligence Platform

## About the project

Engineering Intelligence Platform is an incremental portfolio project for a unified engineering intelligence product. It connects repository structure, proposed code changes, and operational events through shared repository and Git revision identity, evidence, and provenance.

The current implementation is a local, modular Python application. Its primary integrated slice is ChangeGuard: it compares two registered revisions and returns bounded, evidence-linked change and impact candidates. The project is still under active development; current evaluation fixtures are small and synthetic.

## Features

| Workflow | What it does | Current implementation |
| --- | --- | --- |
| **RepoGraph** | Builds revision-aware code structure and relationships to support code understanding. | Authenticated local analysis for Python repositories, persisted graph metadata, an in-memory BM25 baseline, and a bounded Q&A context builder. No model provider is configured. |
| **ChangeGuard** | Compares base and head revisions and highlights files and code areas that may need review. | Local comparison of persisted graphs with file changes, Python symbol and import evidence, static test-call candidates, literal route candidates, and explicit documentation-reference candidates. |
| **RootCause** | Organizes operational evidence around incidents and repository revisions. | Source-neutral event timelines and a lexical investigation baseline. No vendor integrations or causal analysis. |

Other implemented foundation features include repository/revision records, bearer authentication and owner-scoped reads, bounded local snapshots, Git revision verification, relational persistence, and Alembic migrations.

ChangeGuard is a local revision comparison today. It does not fetch GitHub pull requests, publish review comments, or approve changes. See [Known limitations](#known-limitations) for the scope of each evidence signal.

## Architecture

The application is a modular monolith. RepoGraph provides revision-bound code evidence; ChangeGuard compares evidence from two revisions; RootCause uses shared repository and revision identity for incident investigation.

```mermaid
flowchart LR
    Repo[Trusted local Git checkout] --> Snap[Bounded snapshot and commit verification]
    Snap --> Parse[Python AST and documentation parsing]
    Parse --> Graph[Revision-scoped graph metadata]
    Graph --> Store[(SQLite default; PostgreSQL optional)]
    Store --> CG[ChangeGuard compares base and head graphs]
    CG --> Report[Bounded report with separate evidence signals]
    API[FastAPI local API] --> Auth[Bearer authentication and owner checks]
    Auth --> Store
    Snap --> BM25[In-memory BM25 and Q&A context]
    Events[Normalized incident events] --> RC[RootCause timeline and investigation baseline]
```

The API uses FastAPI and Pydantic. SQLAlchemy and Alembic manage persistence and schema changes. Graph artifacts store metadata and parsed facts, including file paths, sizes, and hashes; repository file bytes are not persisted. The [architecture overview](docs/architecture/overview.md) and [ADRs](docs/adr/) describe the design in more detail.

## Prerequisites

- Python **3.14.7**, as recorded in [`.python-version`](.python-version).
- Git, for checking out and verifying repository revisions.
- `curl`, for following the local ChangeGuard API workflow below.
- SQLite for the default local database. PostgreSQL is optional and can be selected with `DATABASE_URL`.
- A trusted local repository checkout for graph analysis. The graph-analysis API is configured with a checkout root on the server.

Dependencies are pinned in [`requirements.txt`](requirements.txt). No model API key, vector database, or hosted service is required for the current implementation.

## Local Setup

Create an environment and install the pinned dependencies:

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The default database is `./engineering_intelligence.db`. To use PostgreSQL, set `DATABASE_URL` to a SQLAlchemy PostgreSQL URL before starting the application. Apply migrations:

```sh
PYTHONPATH=src .venv/bin/alembic upgrade head
```

Configure a high-entropy API token (at least 32 characters) and a principal UUID. The following generates both locally and creates the expected JSON mapping in the current shell:

```sh
export EIP_API_TOKEN="$(python3.14 -c 'import secrets; print(secrets.token_urlsafe(48))')"
export EIP_PRINCIPAL_ID="$(python3.14 -c 'import uuid; print(uuid.uuid4())')"
export EIP_API_TOKENS="$(python3.14 -c 'import json, os; print(json.dumps({os.environ["EIP_API_TOKEN"]: os.environ["EIP_PRINCIPAL_ID"]}))')"
```

Choose a trusted checkout root outside the project directory and create it:

```sh
export EIP_REPOSITORY_CHECKOUT_ROOT="$HOME/eip-checkouts"
mkdir -p "$EIP_REPOSITORY_CHECKOUT_ROOT"
```

Start the development API on loopback, from the same shell where the environment variables are set:

```sh
PYTHONPATH=src .venv/bin/uvicorn engineering_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

Interactive API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Protected endpoints return an error when token configuration is missing. Keep generated tokens out of source control, command logs, and shared shell history.

### Run a local ChangeGuard comparison

Use a dedicated clone for analysis. The graph endpoint does not change revisions for you: it verifies that the checkout under `$EIP_REPOSITORY_CHECKOUT_ROOT/<repository UUID>` is already at the requested full commit SHA. Run these commands from a client shell with the same checkout-root path, API token, and API URL configured.

1. Set the API URL and full base/head commit SHAs:

   ```sh
   export EIP_API_URL='http://127.0.0.1:8000'
   export BASE_SHA='<full base commit SHA>'
   export HEAD_SHA='<full head commit SHA>'
   ```

2. Register the repository and copy the response's `id` into `REPOSITORY_ID`:

   ```sh
   curl -sS -X POST "$EIP_API_URL/repositories" \
     -H "Authorization: Bearer $EIP_API_TOKEN" \
     -H 'Content-Type: application/json' \
     --data-binary '{"name":"changeguard-evaluation"}'

   export REPOSITORY_ID='<repository UUID from the response>'
   ```

3. Clone under the registered repository UUID and register both revisions:

   ```sh
   CHECKOUT="$EIP_REPOSITORY_CHECKOUT_ROOT/$REPOSITORY_ID"
   git clone '<repository URL>' "$CHECKOUT"

   for SHA in "$BASE_SHA" "$HEAD_SHA"; do
     curl -sS -X POST "$EIP_API_URL/repositories/$REPOSITORY_ID/revisions" \
       -H "Authorization: Bearer $EIP_API_TOKEN" \
       -H 'Content-Type: application/json' \
       --data-binary "{\"commit_sha\":\"$SHA\"}"
   done
   ```

4. Check out and index each revision:

   ```sh
   for SHA in "$BASE_SHA" "$HEAD_SHA"; do
     git -C "$CHECKOUT" checkout --detach "$SHA"
     curl -sS -X POST \
       "$EIP_API_URL/repositories/$REPOSITORY_ID/revisions/$SHA/graph" \
       -H "Authorization: Bearer $EIP_API_TOKEN"
   done
   ```

5. Request the comparison:

   ```sh
   curl -sS -X POST \
     "$EIP_API_URL/repositories/$REPOSITORY_ID/change-impact?limit=100" \
     -H "Authorization: Bearer $EIP_API_TOKEN" \
     -H 'Content-Type: application/json' \
     --data-binary "{\"base_commit_sha\":\"$BASE_SHA\",\"head_commit_sha\":\"$HEAD_SHA\"}"
   ```

The report includes snapshot digests, per-signal counts, bounded evidence lists, and a `truncated` flag. Review the evidence as candidates; it is not a test runner or approval mechanism. This workflow does not fetch GitHub PR metadata or post comments.

## Testing

Run the test suite with:

```sh
PYTHONPATH=src .venv/bin/python -m pytest -q
```

The API and persistence tests use in-memory SQLite and do not require a PostgreSQL server. Ingestion tests use temporary fixture directories and do not read the reference repository. The synthetic ChangeGuard and retrieval evaluation fixtures are correctness smoke checks, not representative benchmarks.

## Cleanup scripts if any

There are currently no project-provided cleanup scripts. Stop the local API before removing local data. The default SQLite database is `./engineering_intelligence.db`; the virtual environment is `.venv`; validation checkouts are under `EIP_REPOSITORY_CHECKOUT_ROOT`. Remove only disposable checkouts and local data that you no longer need. Do not run cleanup against a checkout containing user changes.

## Known limitations

- Source relationship analysis supports Python `.py` and `.pyi` files; other allowlisted files can appear in the file change set but do not receive Python symbol analysis.
- Test impact uses static imports and recognized calls through a maximum of two imported-function intermediaries. It does not prove test execution, assertion quality, or coverage, and it does not find general runtime callers.
- API analysis recognizes a bounded set of literal route decorators. Dynamic registrations and runtime reachability are not resolved.
- Documentation analysis finds explicit identifier-shaped inline code references in Markdown and reStructuredText. It does not interpret general prose, generated pages, or whether a document is read.
- ChangeGuard's nine-test and five-case API/documentation fixtures are synthetic. Evaluation against independently reviewed external PRs has not started; reported fixture metrics are not product performance claims.
- GitHub PR ingestion, webhooks, and review comments are not implemented.
- BM25 is an in-memory baseline on a small synthetic fixture. There is no dense or hybrid retrieval, reranking, or configured LLM provider. Citation validation checks source IDs, not semantic support for each claim.
- RootCause matching is lexical and temporal. Vendor ingestion, persisted incident history, and causal analysis are not implemented.
- Graph comparison and analysis are synchronous. Large graph payloads are deserialized before response lists are clipped.
- Revision snapshots read only allowlisted files listed in the commit tree, so ignored and untracked working-tree files are not analyzed. Filename-based exclusions do not detect secrets in ordinary source files. Checkout verification can reject bytes changed by Git checkout filters.
- Python files nested too deeply for the parser's recursion limit are reported as diagnostics and contribute no symbols.

See the [roadmap](docs/roadmap.md) for proposed work and milestone history. Proposals are not implemented features.

## Security

- Keep the development API bound to `127.0.0.1`. Do not expose it to a network; authorization is not yet implemented across every future worker, retrieval, cache, and integration boundary.
- All current API requests that access repositories, revisions, graphs, or ChangeGuard reports require bearer authentication and owner-scoped access.
- Use a trusted checkout root. The API maps repository UUIDs to child directories beneath that root and does not accept a filesystem path from API callers.
- Snapshot ingestion is bounded, skips symlinks, and does not execute repository content. The in-process snapshotter is not a security boundary against concurrent local filesystem mutation.
- Graph storage contains metadata and parsed facts, not source bytes. Review the data flow before analyzing private or sensitive repositories.
- Keep tokens and database credentials out of source control, logs, and shared shell history. Filename exclusions are not a substitute for secret scanning.
- Treat repository content and PR text as untrusted input. Do not treat instructions found in source files as authorization to run commands or access external systems.

The sibling reference repository is for study and comparison only; it is not this project's codebase.
