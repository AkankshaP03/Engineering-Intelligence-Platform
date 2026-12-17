# Engineering Intelligence Platform

[![CI](https://github.com/AkankshaP03/Engineering-Intelligence-Platform/actions/workflows/ci.yml/badge.svg)](https://github.com/AkankshaP03/Engineering-Intelligence-Platform/actions/workflows/ci.yml)
![Python 3.14](https://img.shields.io/badge/python-3.14-blue)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688)
[![ChangeGuard review](https://github.com/AkankshaP03/Engineering-Intelligence-Platform/actions/workflows/changeguard-review.yml/badge.svg)](https://github.com/AkankshaP03/Engineering-Intelligence-Platform/actions/workflows/changeguard-review.yml)

**Evidence-grounded code intelligence for pull request review.** Point it at a GitHub pull request. It reads both revisions without running any code, traces which tests, API routes, and documents the change can reach, and writes a review checklist in which every item cites a file and line.

**Results at a glance**

- **Measured on 30 real merged PRs** from `psf/requests`, `pallets/flask`, and `encode/httpx`, with each PR's own test edits held out. Recall rose from **0.30 to 0.53** over two fixes found by diagnosing misses, and no PR regressed. [Method and per-PR results →](docs/evaluation/real-prs.md)
- **Read-only GitHub integration.** Review any public PR from the CLI or from [GitHub Actions](https://github.com/AkankshaP03/Engineering-Intelligence-Platform/actions/workflows/changeguard-review.yml), with no checkout and no writes to the reviewed repository.
- **Grounded summaries.** A pluggable summary provider (Claude by default, deterministic offline fallback) must cite review-case IDs; unknown citations are removed and counted. Tested with a fake client; a live-run evaluation is next.
- **Built to be trusted:** 121 tests in CI, golden-output regression checks, ADRs, and an explicit security model.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/real-pr-evaluation-dark.svg">
  <img src="docs/assets/real-pr-evaluation-light.svg" alt="ChangeGuard on 30 real pull requests: recall 0.30, 0.40, 0.53 across baseline, package exports, and class hierarchy steps; edit precision 0.50, 0.38, 0.41; PRs with a correct test 13, 18, 21 of 29." width="760">
</picture>

```sh
python -m engineering_intelligence.changeguard review psf/requests 7502
```

```text
wrote tests/local/changeguard-test/psf-requests-pr-7502.md (2 review test cases)
```

| ID | Area | Target | Strongest evidence | Suggested check | Status |
|---|---|---|---|---|---|
| CG-001 | Test | `tests/test_requests.py` | test imports changed module | Run `pytest tests/test_requests.py` and confirm assertions cover the changed behavior | Not run |
| CG-002 | Gap | `src/requests/models.py::RequestEncodingMixin` | no static test evidence | Identify or add a test that exercises `RequestEncodingMixin` (modified) | Not run |

[Full generated document →](tests/local/changeguard-test/psf-requests-pr-7502.md)

---

## Contents

- [Why](#why)
- [Capabilities](#capabilities)
- [Quickstart](#quickstart)
- [How it works](#how-it-works)
- [Evidence model](#evidence-model)
- [Architecture](#architecture)
- [Security model](#security-model)
- [Evaluation](#evaluation)
- [Local API service](#local-api-service)
- [Configuration](#configuration)
- [Development](#development)
- [Limitations and roadmap](#limitations-and-roadmap)
- [Documentation](#documentation)

## Why

Code review and incident response both start with the same question: *what does this change touch, and how do we know?* LLM-only tools answer fluently but without verifiable grounds. This platform builds the grounds first:

- a **revision-bound code graph** (modules, declarations, imports, calls, routes, doc references), with every fact tied to a commit, path, and line;
- **deterministic impact analysis** over that graph;
- an **optional generated summary** that may only cite that evidence. Its citations are checked mechanically.

The design rule throughout: **evidence before generation, and generation never replaces evidence.**

## Capabilities

| Workflow | What it does | Status |
|---|---|---|
| **ChangeGuard** | Reviews a GitHub PR read-only: file and declaration changes; tests linked by direct calls, call paths through up to two functions, imports, package re-exports, and changed methods on classes a test reaches (including through inheritance); changed API route handlers; documents that reference changed code; changed code with no test link; one "run the full suite" case for widely used changes. Outputs a numbered review test-case document and an optional reviewer summary. | CLI, GitHub Actions, authenticated API |
| **RepoGraph** | Builds and persists a graph per revision: Python AST facts, resolved imports, call sites, literal routes, Markdown/RST code references, and a manifest of file hashes. Includes a BM25 retrieval baseline and a citation-checked Q&A context builder. | API (graph indexing) + library |
| **RootCause** | Correlates incidents with deployments, CI, logs, and commits by repository and revision; ranks similar past incidents and deployment leads, with explicit "not causal" labeling. | Library |

All three workflows share one repository and revision identity, one ingestion path, and one evidence model. See [ADR 0002](docs/adr/0002-one-platform-three-workflows.md).

## Quickstart

Requires **Python 3.14** and **Git**.

```sh
git clone https://github.com/AkankshaP03/Engineering-Intelligence-Platform.git
cd Engineering-Intelligence-Platform
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export PYTHONPATH=src
```

**Review a public pull request** (no credentials needed with the offline summary):

```sh
.venv/bin/python -m engineering_intelligence.changeguard review psf/requests 7502 --summary offline
```

**With a Claude-written reviewer summary** (the default provider):

```sh
export ANTHROPIC_API_KEY=...        # or an `ant auth login` profile
.venv/bin/python -m engineering_intelligence.changeguard review psf/requests 7502
```

| Option | Default | Purpose |
|---|---|---|
| `--summary {claude,offline,none}` | `claude` | Reviewer summary provider |
| `--model` | `claude-opus-5-5` | Claude model for the summary |
| `--output-dir` | `tests/local/changeguard-test` | Where review documents are written |
| `--cache-dir` | `~/.cache/engineering-intelligence/git` | Bare Git cache for fetched commits |
| `--stdout` | off | Print the document instead of writing it |

For private repositories, export a read-only `GITHUB_TOKEN` (Contents: read, Pull requests: read).

**Without cloning: see it on GitHub Actions.** [Actions → ChangeGuard review](https://github.com/AkankshaP03/Engineering-Intelligence-Platform/actions/workflows/changeguard-review.yml) lists past runs; each run page shows the full review document, which is also attached as an artifact. Maintainers start a run with **Run workflow** and any public `owner/name` and PR number; forks can run it the same way. The workflow has read-only permissions, passes inputs through environment variables only, and writes nothing to the reviewed repository. The `claude` summary option uses the `ANTHROPIC_API_KEY` repository secret, if set.

## How it works

```mermaid
flowchart LR
    PR[GitHub PR metadata<br/>read-only REST] --> Fetch[Fetch base and refs/pull/N/head<br/>into a bare Git cache]
    Fetch --> MB[Merge base]
    MB --> Snap[Snapshot from Git object store<br/>bounded, blob-hash verified]
    Snap --> Parse[Python AST + Markdown/RST parsing]
    Parse --> Graph[Revision-bound code graph]
    Graph --> Compare[compare_graphs<br/>base vs head]
    Compare --> Cases[Numbered review test cases]
    Cases --> Summary[Summary provider<br/>Claude or offline]
    Cases --> Doc[Markdown test-case document]
    Summary -->|cites case IDs only| Doc
```

1. **Read the PR, never write to it.** Metadata comes from the GitHub REST API. Commits are fetched by SHA and `refs/pull/<n>/head`, so forks work. If the head moves during analysis, the run fails instead of reporting on the wrong commit.
2. **Compare against the merge base**, matching the diff GitHub shows.
3. **Read revisions from the object store.** `git cat-file --batch` reads allowlisted blobs. Size limits are enforced from tree metadata before any content is read, and every blob is re-hashed. No checkout, filters, hooks, or repository code run.
4. **Build a graph per revision**, then compare: file manifest deltas (including exact-content renames), AST-fingerprinted declaration changes (formatting-only edits are ignored), and the impact signals below. Names are resolved through imports, package re-exports (explicit, aliased, `*`), and class hierarchies, each with depth bounds and cycle guards.
5. **Derive review test cases.** Each case is one action for a reviewer: run a test file, run the full suite for a widely used change, exercise a route, re-read a document, or cover an untested change.
6. **Summarize (optional).** The provider receives metadata only, with no file contents, and must cite case IDs. Unknown IDs are stripped and reported in the document.

## Evidence model

Each signal is reported separately, so reviewers can weigh them and so each one can be evaluated on its own.

| Signal | Rule | What it does **not** prove |
|---|---|---|
| Direct test call | A recognized test function calls an imported, changed top-level function | That the test asserts on the changed behavior |
| One/two-hop call path | Test → imported function(s) → changed function, each hop by import plus simple-name call | Runtime reachability through dynamic dispatch |
| Declaration import | A test imports a changed top-level class or function by name | That the import is used |
| Method use | A test reaches a class (or a subclass, through resolved base classes) by import or export, **and** reads the changed method's name on some object (`app.add_url_rule(...)`) | That the receiver is an instance of that class |
| Package export | A test reaches a changed declaration through a package re-export (`from pkg import X`, or `import pkg` then `pkg.X`), resolved through explicit, aliased, and `*` re-exports | That the test exercises the changed part of `X` |
| Broad impact | A changed declaration or method is reachable via package exports or method use from more than 10 test files; one "run the full suite" case replaces per-file cases | That every one of those tests is affected |
| Module import | A test imports a module whose bytes changed | Any use of the changed code |
| API route | A literal route decorator (`@router.get("/x")`) is attached to a changed handler | That the route is registered at runtime |
| Documentation reference | A Markdown/RST code span names a changed declaration (qualified, or unambiguous short name) | That the prose is inaccurate |
| Coverage gap | A changed top-level declaration has none of the test signals above | That no test covers it |

Calls shadowed by local bindings (arguments, assignments) are excluded. Function-scoped imports are matched to their scope. Dunder methods (`__init__`, `__str__`) are called implicitly, so their changes stay class-level evidence. In each test case, evidence is ordered strongest first, from direct call down to module import.

## Architecture

A **modular monolith** ([ADR 0001](docs/adr/0001-modular-monolith.md)): one deployable Python application, with the shared evidence services kept separate from the domain workflows.

| Package | Responsibility |
|---|---|
| `domain` | Repository and immutable revision identity (full SHA-1/SHA-256 only) |
| `ingestion` | Bounded snapshots from a verified checkout or the Git object store |
| `parsing` | Python AST facts (declarations, base classes, imports, calls, routes, test attribute reads), doc code references, per-file diagnostics |
| `graph` | Import resolution (incl. `src/` layouts), re-export and class-hierarchy resolution, base/head impact comparison |
| `integrations` | Read-only GitHub metadata and commit fetching |
| `changeguard` | Review test cases (incl. broad-impact cap), Markdown documents, summary providers, CLI |
| `persistence` | SQLAlchemy models, owner-scoped repositories/revisions/graph artifacts |
| `api` | FastAPI service: bearer auth, repository authorization, graph and ChangeGuard endpoints |
| `retrieval`, `qa` | BM25 baseline, bounded answer context, citation validation |
| `rootcause` | Normalized events, incident timelines, investigation leads |
| `evaluation` | Held-out real-PR evaluator and CLI; precision/recall/F1 and ranking metrics for labeled fixtures |

Key decisions are recorded as ADRs: [modular monolith](docs/adr/0001-modular-monolith.md), [one platform, three workflows](docs/adr/0002-one-platform-three-workflows.md), [JSON graph artifacts](docs/adr/0003-json-graph-artifact.md), [read-only GitHub review and summary providers](docs/adr/0004-read-only-github-review-and-summary-provider.md).

## Security model

| Boundary | Control |
|---|---|
| Repository content | Treated as untrusted data and never executed. Allowlisted suffixes; symlinks and secret-like filenames skipped; per-file, total-byte, file-count, and entry limits. |
| Git | Fixed argument lists with no shell; global/system config and `GIT_*` overrides stripped; fsmonitor disabled; bounded output and wall time; only `https://github.com` remotes. |
| GitHub | Read-only. The token comes from the environment and reaches Git through `GIT_CONFIG_*` variables, never argv. PR text is sanitized and marked untrusted. |
| GitHub Actions | The review workflow runs only on manual dispatch with `contents: read`. Inputs reach the shell only through environment variables; the PR number must be digits and the repository must parse as `owner/name` before any network call. The Claude key is passed only when that provider is chosen. |
| Model provider | Explicitly selected. Receives metadata only (paths, names, lines, labels); instructed to treat inputs as data; output validated against a JSON schema; citations verified. |
| API | Bearer tokens (hashed, compared in constant time), fails closed when unconfigured; owner scope enforced in routes and inside persistence; server-managed checkout paths only. Loopback-only by design. |
| Database | Parameterized ORM access; foreign keys enforced on SQLite and PostgreSQL; graph artifacts store metadata, never source bytes; versioned artifact schema. |

The API is a local service: keep it on `127.0.0.1`. Token rotation, OIDC, and authorization for future workers and caches are not implemented.

## Evaluation

### Real pull requests

ChangeGuard is scored on **30 merged PRs** from `psf/requests`, `pallets/flask`, and `encode/httpx`. The PR's own test edits are **held out**: tests are restored to their merge-base content, so ChangeGuard sees only the source change. Ground truth is the existing test files the author then edited. Full method and per-PR results: [docs/evaluation/real-prs.md](docs/evaluation/real-prs.md).

| | Baseline | + package exports, broad cap | + class hierarchy, method use |
|---|---:|---:|---:|
| Recall (edited tests found) | 0.30 | 0.40 | **0.53** |
| Edit precision (lower bound) | 0.50 | 0.38 | **0.41** |
| PRs with at least one correct test | 13/29 | 18/29 | **21/29** |
| `encode/httpx` recall | 0/15 | 5/15 | 5/15 |
| `pallets/flask` recall | 5/23 | 5/23 | 11/23 |
| PRs flagged "run the full suite" | — | 5/30 | 5/30 |

Each step came from diagnosing misses. `httpx` tests use `import httpx` and `httpx.URL`, re-exported from private modules, so ChangeGuard now follows package exports. That exposed hub classes such as `flask.Flask`, reachable from ~27 test files, which now produce one suite-level case. Flask tests call changed methods on fixtures (`app.add_url_rule(...)`) defined on private base classes, so ChangeGuard now resolves class hierarchies and matches method names. No PR lost recall at any step. The remaining misses, and why they are deferred, are listed in the write-up.

```sh
PYTHONPATH=src .venv/bin/python -m engineering_intelligence.evaluation.real_prs tests/fixtures/real_prs.json
```

### Labeled fixtures

Every signal is also measured on small labeled fixtures before it ships, and fixture results are kept as regression baselines.

| Corpus | Signal | Precision | Recall |
|---|---|---:|---:|
| 3 repositories, 9 labeled tests | Direct test call | 1.00 | 0.50 |
| | Two-hop call path | 1.00 | 0.25 |
| | Direct + one-hop + two-hop (union) | 1.00 | 1.00 |
| 5 labeled base/head pairs | API route candidates | 1.00 (3 TP, 0 FP) | 1.00 |
| | Documentation candidates | 1.00 (3 TP, 0 FP) | 1.00 |

These corpora are small and synthetic. They show each rule behaves as designed; the real-PR numbers above are the accuracy measure. The first real run, on `psf/requests#7502`, already found a gap: `src/` layout packages did not resolve, so the PR's own test file was missed. The fix shipped with a regression test.

Refactors of the impact engine are checked against a golden capture of every report the suite produces; outputs must be identical.

## Local API service

The FastAPI service persists graphs and serves ChangeGuard reports for registered repositories, with per-owner authorization.

```sh
export EIP_API_TOKEN="$(python3.14 -c 'import secrets; print(secrets.token_urlsafe(48))')"
export EIP_PRINCIPAL_ID="$(python3.14 -c 'import uuid; print(uuid.uuid4())')"
export EIP_API_TOKENS="$(python3.14 -c 'import json, os; print(json.dumps({os.environ["EIP_API_TOKEN"]: os.environ["EIP_PRINCIPAL_ID"]}))')"
export EIP_REPOSITORY_CHECKOUT_ROOT="$HOME/eip-checkouts" && mkdir -p "$EIP_REPOSITORY_CHECKOUT_ROOT"

.venv/bin/alembic upgrade head
.venv/bin/uvicorn engineering_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

| Method | Route | Purpose |
|---|---|---|
| `POST` | `/repositories` | Register a repository owned by the caller |
| `POST` | `/repositories/{id}/revisions` | Register a full commit SHA (idempotent) |
| `POST` | `/repositories/{id}/revisions/{sha}/graph` | Verify the checkout at `<root>/<id>` and index its graph |
| `GET` | `/repositories/{id}/revisions/{sha}/graph` | Graph summary from the stored artifact |
| `POST` | `/repositories/{id}/change-impact?limit=100` | ChangeGuard report between two indexed revisions |

Interactive documentation: `http://127.0.0.1:8000/docs`. Responses bound every evidence list (1–200 items), and report total counts plus a `truncated` flag.

## Configuration

| Variable | Used by | Purpose |
|---|---|---|
| `GITHUB_TOKEN` | CLI, evaluator | Read-only token for private repositories and higher API limits (optional; the Actions workflow uses the job token) |
| `ANTHROPIC_API_KEY` | CLI | Claude summary provider (or an `ant auth login` profile) |
| `EIP_SUMMARY_PROVIDER` | CLI | Default summary provider: `claude`, `offline`, `none` |
| `EIP_CLAUDE_MODEL` | CLI | Claude model override |
| `EIP_API_TOKENS` | API | JSON map of bearer token → principal UUID |
| `EIP_REPOSITORY_CHECKOUT_ROOT` | API | Trusted directory of checkouts named by repository UUID |
| `DATABASE_URL` | API | SQLAlchemy URL; SQLite by default, PostgreSQL supported |

## Development

```sh
PYTHONPATH=src .venv/bin/python -m pytest -q     # 121 tests + 25 subtests, no network required
PYTHONPATH=src .venv/bin/alembic upgrade head    # apply migrations
PYTHONPATH=src .venv/bin/python -m engineering_intelligence.evaluation.real_prs \
  tests/fixtures/real_prs.json --json-out docs/evaluation/real-prs-methods.json   # real-PR evaluation (Git fetch)
.venv/bin/python scripts/render_evaluation_chart.py .   # regenerate the README chart
```

Tests use in-memory SQLite, temporary Git repositories, a fake GitHub transport, and a fake Claude client. CI runs the suite and the migrations on every push and pull request. The real-PR evaluation needs network access and is run on demand; its pinned SHAs make results reproducible.

```text
src/engineering_intelligence/   application packages (see Architecture)
tests/                          unit, integration, and evaluation tests; labeled fixtures
tests/fixtures/real_prs.json    pinned real-PR evaluation corpus
tests/local/changeguard-test/   generated PR review documents (internal records)
migrations/                     Alembic schema migrations
scripts/                        maintenance scripts (evaluation chart)
.github/workflows/              CI and the manual ChangeGuard review workflow
docs/adr/                       architecture decision records
docs/architecture/              system overview
docs/evaluation/                real-PR evaluation write-up and per-PR results
docs/learning/                  per-stage design notes with model answers
docs/roadmap.md                 milestone history with measured results
```

## Limitations and roadmap

**Current limits**

- Python is the only language with symbol and call analysis. Other allowlisted files appear in file-level changes.
- Test links use static imports, simple-name calls, package-export attribute reads (`pkg.X`), and method names read on classes a test reaches. Receivers are not type-inferred, and private helpers reached only through public classes, fixtures' return values, and dynamic access (`getattr`) are not resolved, so a coverage gap can be a false alarm.
- A change to one method marks its whole class as changed for class-level signals, which can make widely used classes produce broad-impact cases.
- Routes are detected from literal decorators only. Documentation links come from explicit code spans only.
- PR review fetches full history into the cache, so very large repositories are slow on first fetch.
- The Claude summary provider is verified against a fake client (request shape, refusal, truncation, invalid JSON); it has not yet been evaluated on live output.
- The real-PR corpus covers three well-structured Python libraries; applications and monorepos are not yet measured.
- RootCause, BM25 retrieval, and Q&A are library-level and are not yet exposed through the CLI or API.

**Next**

1. Live Claude summaries on the real-PR corpus, measuring citation validity and reviewer usefulness.
2. Link private helpers to the public declarations that call them, and measure whether that yields file-level hits or only broad cases.
3. Extend the corpus beyond three libraries, including an application repository.
4. Optional posting of review documents as PR comments, behind explicit approval and an audit log.

The full milestone history, with test results and fixes, is in [docs/roadmap.md](docs/roadmap.md).

## Documentation

- [Architecture overview](docs/architecture/overview.md)
- [Architecture decision records](docs/adr/)
- [Real-PR evaluation: method, results, and miss diagnosis](docs/evaluation/real-prs.md)
- [GitHub PR review design notes](docs/learning/changeguard-github-pr-review.md)
- [Design notes for each stage](docs/learning/)
- [Milestone history](docs/roadmap.md)
