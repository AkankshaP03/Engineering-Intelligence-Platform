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

Implemented now: immutable Repository and Revision domain records; a FastAPI local development API; SQLAlchemy persistence; Alembic schema migration; and API integration tests. Revisions are unique within a repository by `(repository_id, commit_sha)`, so retrying the same create request is idempotent. Invalid abbreviated hashes are rejected by request validation before the persistence operation.

The shared ingestion package can create bounded, deterministic in-memory snapshots from a selected local directory. It filters by a source/text suffix allowlist, skips symlinks and common generated directories, excludes several known secret-like filenames, caps included files and traversed entries, and computes per-file and whole-snapshot SHA-256 digests. `snapshot_git_revision` additionally binds a verified snapshot to a Repository and full Git Revision.

The Python parser consumes snapshot bytes and extracts module names, class/function declarations, qualified names, imports, literal route-shaped decorators, and source line ranges. Markdown/RST parsing records identifier-shaped inline-code references without retaining document text. A syntax or encoding error in one file becomes a diagnostic; other files continue parsing. Python parsing is currently limited to `.py` and `.pyi`.

For revision-bound work, `snapshot_git_revision` verifies the selected Git root and `HEAD`, reads only the allowlisted blob paths listed in the commit tree (ignored and untracked working-tree files are never read), and computes Git blob IDs from those working-tree bytes to reject missing, replaced, or modified files. The caller associates that checkout with a Repository UUID; remote URL ownership is not yet stored or verified. The parser propagates repository ID, commit SHA, and snapshot digest. `build_import_graph` refuses unbound or cross-revision parse results and emits module nodes plus import edges with source path/line, imported names, and a resolution status. Local imports resolve only when a module name maps to exactly one file; duplicate names remain explicitly ambiguous. Standard-library and third-party modules absent from the snapshot are marked `not_in_snapshot`.

`compare_graphs` compares two graphs from the same repository. It detects added, removed, and byte-modified modules; symbol changes use an attribute-free AST digest so formatting-only edits do not create symbol modifications. The report includes import statements targeting changed modules in both base and head graphs, with importer path, line, requested module, and revision side. This is static import evidence, not proof of runtime calls or symbol usage. The comparison is in memory and is not yet connected to GitHub pull requests.

The lexical retrieval module builds an in-memory BM25 index from a Git-bound `RepositorySnapshot`. It chunks source into overlapping line windows, preserves repository/commit/path/line provenance, uses identifier-aware lexical tokenization, and returns deterministic ranked results. A small labeled fixture measures Precision@K, Recall@K, Hit@K, MRR, and nDCG. The fixture is a correctness smoke test, not a representative performance benchmark. There is no dense retrieval, reranking, or persistence yet.

The Q&A layer builds a character-bounded context from those hits, labels each excerpt `[S1]`, `[S2]`, and retains revision/path/line metadata. A provider protocol is defined but no model adapter is installed or selected. The citation checker confirms that cited labels exist in the retrieved context and that answers with evidence include at least one citation. It does not verify semantic entailment; that requires a separate claim-level evaluation.

The initial RootCause slice uses normalized event records and an incident anchor. It selects events from the same repository within a configurable window around incident open/resolve times, sorts them deterministically, and marks exact revision matches as stronger correlation evidence. Summaries are reduced to one bounded line with common credential patterns redacted; raw event payloads are not retained. This is temporal/revision correlation, not causal analysis.

The investigation service ranks earlier same-repository incidents using weighted lexical Jaccard overlap across incident titles and normalized log/CI/deployment summaries. Results expose shared terms, matching event kinds/IDs, and whether full revision SHAs match; scores are ranking signals, not probabilities. It also creates deployment hypotheses only for deployments before incident opening. A matching revision ranks higher, and each hypothesis links its supporting deployment event while marking counterevidence as not evaluated. The report explicitly makes no causal conclusion.

The API accepts bearer tokens from `EIP_API_TOKENS`, a JSON mapping from high-entropy token to principal UUID. Tokens are hashed in memory and compared in constant time. Repository/revision routes require authentication and filter repository lookups by the authenticated owner; revision persistence helpers also require the owner and scope both reads and writes to that repository. Missing resources and another owner's resources both return 404. Missing token configuration fails closed with 503. A nullable owner column preserves existing rows, which remain inaccessible through the API until explicitly assigned. This is a local bootstrap registry, not an OIDC or token-rotation service. Keep the API bound to loopback until authorization covers ingestion, workers, retrieval, caches, and integrations.

The authenticated RepoGraph endpoint accepts only a repository UUID and full commit SHA. It requires the repository and revision to be owned by the caller, resolves the checkout as `<EIP_REPOSITORY_CHECKOUT_ROOT>/<repository_uuid>`, rejects a symlink checkout, and ensures the resolved directory remains beneath the trusted configured root. It then verifies the Git root, HEAD, filtered file set, and working-tree blob bytes against the registered revision before parsing Python and constructing the import graph. The graph is stored in `graph_indexes`, keyed by `(repository_id, commit_sha)` with a composite foreign key to the registered revision. The JSON artifact contains module/symbol metadata, import relationships, imported simple-name call locations, direct call names and lines from recognized test functions, parse diagnostics, and the snapshot digest; it contains no source bytes. Older artifacts without the optional call fields still load. Owner-scoped persistence helpers enforce authorization on save and load. `GET` on the graph route returns a bounded summary from the stored artifact without reading the checkout. Checkout paths are server-managed; callers cannot submit a filesystem path. Analysis remains synchronous. The trusted checkout root and contents are still subject to local filesystem mutation; keep this API loopback-only.

The ChangeGuard API accepts two full commit SHAs for one owned repository and loads both registered, owner-scoped graph artifacts. It delegates comparison to the deterministic `compare_graphs` service and returns changed module/symbol metadata plus static importer paths and line numbers from both revisions. It labels Python test modules with direct imports of changed modules as module-level candidates, separately identifies imports of changed top-level functions/classes as symbol-level candidates, reports direct test-function calls, and identifies one-intermediate-function paths from tests to changed functions. Snapshot digests preserve the graph versions used in the report. Each evidence list is capped at 200; total counts and a `truncated` flag show when results were clipped. Each signal has a separate evidence label. None proves test execution, assertion quality, general runtime call coverage, or causal effect.

Test-impact signals recognize common Python test paths (`tests/`, `test/`, `test_*.py`, and `*_test.py`) and rely on resolved import edges. The module-level rule reports tests importing a changed module. The symbol-level rule requires an explicitly imported changed top-level declaration. The direct-call rule also requires a matching name call inside a test function. The one-intermediate-function rule follows a test call to an imported top-level function and one imported changed function called inside it. It preserves import and call lines from both revisions. This initial path resolver does not support attribute calls, local shadowing, methods, helper chains, or multiple intermediate functions. In the five-test Stage 15/16 fixture, module, symbol, direct-call, and one-intermediate-path candidates yield P=0.33, 0.50, 1.00, and 1.00, each at R=0.50. Combining direct-call and one-intermediate-path candidates yields P=1.00/R=1.00 on this fixture. This is a five-file smoke result, not representative performance or proof of coverage. Missing revisions or graph artifacts return 404, and malformed hashes return 422.

Stage 17's three-repository, nine-test corpus remains asserted as a historical baseline. Stage 18 filters calls shadowed by local function bindings; Stage 19 adds a separate two-intermediate static path. The current synthetic test corpus measures direct-call P=1.00/R=0.50, two-hop P=1.00/R=0.25, and the union of direct-call, one-hop, and two-hop at P/R=1.00/1.00. Stages 20–27 add syntactic route-handler evidence and explicit Markdown/RST code-span references to changed symbols. Stages 28–35 carry a metadata-only manifest for every allowlisted file into persisted graphs and compare base/head file paths, including non-Python files and conservative exact-content renames. A five-case API/docs fixture checks route and documentation signals with negative controls, but does not establish representative accuracy. Dynamic route registration and ambiguous short documentation names are excluded. All ChangeGuard signals remain static and do not prove execution or coverage.

Stage 36 hardening: a Python file too deeply nested for recursive AST traversal becomes a per-file diagnostic. `get_repository` requires an owner. Graph artifacts record `schema_version` (unversioned rows load as legacy; unknown versions return 409). SQLite connections enforce foreign keys. ChangeGuard builds one lookup index per revision side and one depth-parameterized walker for one- and two-intermediate test-call paths; reported evidence is unchanged.

Stages 37–38 (ADR 0004): `python -m engineering_intelligence.changeguard review owner/name N` reads one GitHub pull request read-only. It fetches the base SHA and `refs/pull/N/head` into a bare Git cache, compares the merge base with the head, and snapshots both commits from the Git object store (`snapshot_git_commit`: tree sizes checked against limits before reading, blobs re-hashed, no checkout). It derives numbered review test cases (test files, API routes, documents, coverage gaps) and writes a deterministic Markdown document to `tests/local/changeguard-test/`. An optional reviewer summary comes from a provider interface: Claude (`claude-opus-5-5`, JSON-schema output) by default, or a deterministic offline provider. Providers receive metadata only and must cite case IDs; unknown citations are removed. Import resolution also recognizes `src/` layouts when `src/` is not itself a package.

The default database uses SQLite for local development and tests. `DATABASE_URL` can select PostgreSQL.

Not implemented: graph search/retrieval, runtime call relationships beyond direct calls in recognized test functions, comprehensive test impact, dynamic API registration and broad prose/generated API/docs impact, hosted GitHub PR ingestion/comments/webhooks, dense/hybrid retrieval, reranking, a selected LLM provider, vendor-specific RootCause ingestion, durable historical incident retrieval, broader causal analysis, authorization for workers/retrieval/caches/integrations, token rotation, OIDC, and deployment. The graph analysis endpoint is synchronous and uses an administrator-configured checkout root. The graph JSON schema is an initial persistence format; it is not yet optimized for selective graph queries. Revision snapshots use the commit tree as the file list, so `.gitignore` interpretation is not needed for graph analysis. ChangeGuard's test signals use static parser facts and do not prove execution or coverage. BM25 currently indexes in-memory line chunks and has only been evaluated on a tiny synthetic fixture. Citation checking validates IDs, not claim support. RootCause incident matching and deployment hypotheses are lexical/temporal heuristics; the report makes no causal conclusion. Git checks cover allowlisted snapshot paths only; unsupported file types are outside this graph. Content transformed by checkout filters may fail blob verification. The in-process snapshotter is not a security boundary against concurrent local filesystem mutation and filename exclusions do not detect secrets embedded in ordinary source files.

## Initial technology choices

- FastAPI and Pydantic define and validate the HTTP contract.
- SQLAlchemy maps domain records into relational persistence; Alembic owns schema changes.
- SQLite provides a zero-service local default; PostgreSQL is configurable for deployment.
- Tests use in-memory SQLite and exercise the HTTP layer through FastAPI's test client.

These choices keep the first persistence slice easy to run while preserving a migration path to PostgreSQL. A dedicated vector store, graph database, task queue, and distributed services are deferred until product behavior requires them.
