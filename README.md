# Engineering Intelligence Platform

An incremental portfolio project exploring one integrated engineering intelligence product: understand a codebase, assess the impact of a proposed change, and connect operational events to code revisions.

The platform is organized as a modular monolith. The workflows share repository and revision identity, evidence, relationships, and provenance.

## Product workflows

| Workflow | Purpose | Current state |
| --- | --- | --- |
| **RepoGraph** | Build a revision-bound view of repository structure and dependencies; prepare source-grounded evidence for questions. | Authenticated local analysis and graph-summary readback are implemented for Python repositories. A bounded BM25 retrieval baseline and Q&A context builder exist; no model provider is configured. |
| **ChangeGuard** | Compare base and proposed revisions and surface evidence that may help a reviewer assess change impact. | Local, persisted-graph comparison reports file changes plus static Python symbol, import, test-call, route, and documentation-reference candidates. Hosted GitHub PR ingestion is not implemented. |
| **RootCause** | Organize incident, CI, deployment, log, and commit evidence into an investigation timeline. | Source-neutral event and investigation baselines exist. Vendor ingestion, historical incident persistence, and causal analysis are not implemented. |

## How ChangeGuard works today

1. A repository and full commit SHA are registered through the authenticated local API.
2. The service reads a trusted checkout under a server-configured root, verifies the commit and included file contents, and builds revision-bound graph metadata.
3. After both base and head revisions have graph records, ChangeGuard compares them and returns a bounded report with file changes and separate impact signals.

The file change set covers allowlisted files, including non-Python files, and conservatively pairs unique exact-content renames. Code relationship analysis currently parses `.py` and `.pyi` files. Test candidates use static import and call relationships through a maximum of two imported-function intermediaries. Route candidates come from recognized literal route decorators; documentation candidates come from explicit identifier-shaped Markdown or reStructuredText code spans.

These results are **static evidence candidates**. They do not prove runtime reachability, test execution or coverage, API use, documentation readership, or causation. Dynamic route registration, general runtime callers, deeper call paths, and broad prose or generated-document analysis are outside the current implementation.

## Project status

The codebase includes repository/revision records and persistence, authenticated owner-scoped APIs, bounded local snapshots, revision-aware Python parsing and import graphs, persisted graph metadata, the local ChangeGuard report, BM25 retrieval, a citation-reference-checked Q&A context builder, and RootCause timeline/investigation baselines.

Current evaluation is a **correctness smoke check**, not a representative benchmark. ChangeGuard has a synthetic nine-test corpus for test-impact signals and a five-case synthetic API/documentation fixture. Their metrics describe only those fixtures. Evaluation on independently reviewed external pull requests has not started. The next quality step is to select suitable Python repositories and label a bounded set of real changes before deciding which implementation gaps to address.

Other planned work includes hosted GitHub PR integration, broader independently labeled evaluation, a selected model provider and answer-quality evaluation, vendor-specific operational ingestion, persistence for incident history, and further authorization and deployment hardening. See the [roadmap](docs/roadmap.md) for the milestone record and [architecture overview](docs/architecture/overview.md) for design details.

## Local setup

Use the Python version recorded in [`.python-version`](.python-version). Create an isolated environment and install the pinned dependencies:

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The default database is local SQLite. Set `DATABASE_URL` to a PostgreSQL URL if needed. Apply migrations:

```sh
PYTHONPATH=src .venv/bin/alembic upgrade head
```

Configure `EIP_API_TOKENS` as a JSON object mapping high-entropy bearer tokens (at least 32 characters) to principal UUIDs. Generate tokens locally and keep them out of source control and logs. Protected routes fail closed when token configuration is absent. Existing repositories with no owner must be assigned one before they can be accessed through the API.

Start the development API on loopback:

```sh
PYTHONPATH=src .venv/bin/uvicorn engineering_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

Open the interactive API documentation at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Repository graph analysis also requires `EIP_REPOSITORY_CHECKOUT_ROOT` to point to a trusted local directory. Each checkout must be placed in a child directory named for its registered repository UUID. The API accepts repository IDs and commit SHAs; it does not accept caller-supplied filesystem paths.

Keep the service bound to loopback. Authorization is not yet implemented for every future worker, retrieval, cache, and integration boundary, and no hosted deployment is supported.

## Run a local ChangeGuard comparison

This workflow compares two commits from a local checkout. Use a dedicated clone for analysis: the graph endpoint checks out no revisions itself, and verifies that the clone's current `HEAD` matches the revision being indexed.

1. Start the API with `EIP_API_TOKENS` and `EIP_REPOSITORY_CHECKOUT_ROOT` configured as described above. In the client shell, point `EIP_REPOSITORY_CHECKOUT_ROOT` at that same trusted directory, then set the same token, API URL, and two full commit SHAs:

   ```sh
   export EIP_REPOSITORY_CHECKOUT_ROOT='<same trusted directory configured for the API>'
   export EIP_API_TOKEN='<the configured token>'
   export EIP_API_URL='http://127.0.0.1:8000'
   export BASE_SHA='<full base commit SHA>'
   export HEAD_SHA='<full head commit SHA>'
   ```

2. Register the repository. Copy the returned `id` into `REPOSITORY_ID`:

   ```sh
   curl -sS -X POST "$EIP_API_URL/repositories" \
     -H "Authorization: Bearer $EIP_API_TOKEN" \
     -H 'Content-Type: application/json' \
     --data-binary '{"name":"changeguard-evaluation"}'

   export REPOSITORY_ID='<repository UUID from the response>'
   ```

3. Clone the repository into the server-configured checkout root under that UUID. Register both revisions:

   ```sh
   CHECKOUT="$EIP_REPOSITORY_CHECKOUT_ROOT/$REPOSITORY_ID"
   mkdir -p "$EIP_REPOSITORY_CHECKOUT_ROOT"
   git clone '<repository URL>' "$CHECKOUT"

   for SHA in "$BASE_SHA" "$HEAD_SHA"; do
     curl -sS -X POST "$EIP_API_URL/repositories/$REPOSITORY_ID/revisions" \
       -H "Authorization: Bearer $EIP_API_TOKEN" \
       -H 'Content-Type: application/json' \
       --data-binary "{\"commit_sha\":\"$SHA\"}"
   done
   ```

4. Index each commit. The checkout must be at the matching commit for each request:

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

   The response includes per-signal counts, bounded evidence lists, snapshot digests, and a `truncated` flag. Review each signal as a candidate with source provenance; the report does not approve a change or establish runtime behavior. The workflow is local and revision-based; it does not fetch PRs from GitHub or post comments.

## Run checks

```sh
PYTHONPATH=src .venv/bin/python -m pytest -q
```

The API and persistence tests use in-memory SQLite. Ingestion tests use temporary fixture directories and do not read the reference repository.

## Data handling and security boundaries

- Repository analysis is constrained to a server-configured checkout root and bounded snapshot limits.
- Repository files are not executed during ingestion.
- Graph records store metadata and parsed facts, including paths, sizes, and hashes; source file bytes are not persisted.
- Authentication and repository ownership checks protect the current repository, revision, graph, and ChangeGuard API paths.
- Filename exclusions are not secret detection. Review data handling before using private or sensitive repositories.

See [ADRs](docs/adr/), the [learning roadmap](docs/roadmap.md), and the [ChangeGuard evaluation guide](docs/learning/changeguard-evaluation-corpus.md) for decisions, implementation details, and current evaluation limits.

The sibling reference repository is for study and comparison only; it is not this project's codebase.
