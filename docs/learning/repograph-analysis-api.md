# RepoGraph Analysis API — Stage 10

## Concept

The repository/revision API stores identity and commit metadata, but it does not yet connect those records to code analysis. This stage adds a narrow HTTP workflow that resolves an owned repository's registered commit to a trusted local checkout, verifies the checkout against Git, parses Python, builds the existing import graph, and returns a bounded summary.

The endpoint is:

```text
POST /repositories/{repository_id}/revisions/{commit_sha}/graph
```

The client supplies repository identity and a full commit SHA only. It cannot send a local path. The server administrator configures `EIP_REPOSITORY_CHECKOUT_ROOT`; each checkout is placed under a child directory named with its repository UUID.

```text
Bearer token
  → principal UUID
  → owner-scoped repository and registered revision
  → checkout-root / repository UUID
  → verify Git root, HEAD, tracked source paths, and blob bytes
  → bounded snapshot
  → Python AST parse
  → revision-scoped import graph
  → counts and snapshot digest (no source text)
```

## Why the checkout root is server-managed

Accepting a caller-provided filesystem path would turn an analysis endpoint into a file-reading primitive. Deriving a path from the UUID beneath an administrator-configured root prevents clients from selecting arbitrary locations. The route also rejects a symlink checkout and checks that the resolved directory remains beneath that root.

This is not a complete sandbox against a local process that mutates the checkout concurrently. The configured directory and its contents are trusted local state, the snapshot limits are resource bounds, and the API must remain bound to loopback. A future remote integration should use a separately designed clone/worktree lifecycle with resource isolation and explicit authorization.

## Validation and failure behavior

- Missing or invalid bearer credentials: 401; an empty token registry: 503.
- Unknown or another owner's repository: 404 before resolving a checkout.
- Unregistered revision: 404.
- Abbreviated or malformed SHA: 422.
- Missing checkout root configuration: 503.
- Missing checkout: 404.
- Checkout commit mismatch or unreadable/non-Git checkout: 409.
- Configured snapshot limit exceeded: 413.

Errors avoid returning local absolute paths or source contents. The graph response contains repository and revision identifiers, the snapshot digest, module/symbol/import counts, import resolution counts, and the number of parse diagnostics. It does not return source excerpts.

## Trade-offs and next boundary

The request is synchronous and recomputes the snapshot, parse, and graph on each POST. Stage 11 now persists the revision-bound graph metadata as an owner-scoped JSON artifact, and GET returns its summary without reading the checkout. This keeps the first end-to-end contract simple and avoids premature queue/cache infrastructure, but repeats work and can increase request latency. The JSON artifact must be deserialized as a whole and is not yet a selective graph search index. Consider a worker queue only if measured indexing latency warrants it.

Five API integration tests cover successful revision-bound analysis, authorization/registration failures, fail-closed checkout configuration, a checkout that does not match the registered SHA, and rejection of a symlink checkout. The complete suite passes with 66 tests and 9 subtests. The exact stage row and current results are in `docs/roadmap.md`.

## Model answers

**Why does the endpoint accept a repository UUID instead of a path?** The UUID selects a server-managed checkout within a trusted root, so a caller cannot ask the service to read arbitrary machine files.

**Why check both HEAD and file blob bytes?** HEAD names the commit, but the working tree might have been modified. Comparing allowed file paths and blob hashes confirms the analyzed bytes match that commit.

**Why require a registered revision?** It ensures the request refers to a repository/revision pair already owned and recorded by this principal, rather than using an arbitrary Git object as an analysis target.

**Why return only summary counts?** The first API slice proves the identity, security, and revision-binding flow without exposing large source payloads or committing to a persistence schema. Later retrieval needs its own bounded response and authorization design.

**What changes before background indexing is safe?** Persist the owner/repository/revision identity on each job, re-check ownership in the worker before reading source, enforce checkout-root containment in the worker, make retries idempotent, and test cross-owner job IDs and cancellation/failure behavior.
