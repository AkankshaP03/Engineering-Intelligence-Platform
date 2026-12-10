# API Security Baseline: Stage 9

## What this stage protects

Repository and revision CRUD now requires a bearer token mapped to a principal UUID. New repositories store that owner. Every revision read/write first finds the parent repository under the authenticated owner, so another principal receives the same 404 as an unknown repository.

```text
Authorization: Bearer <token>
  → SHA-256 token digest comparison
  → principal UUID
  → owner-scoped repository query
  → revision read/write under that repository
```

`/health` stays public and returns only a static health marker. With an empty token registry, protected routes fail closed with 503. Missing and invalid tokens return 401 with `WWW-Authenticate: Bearer`.

## Configuration and trade-offs

`EIP_API_TOKENS` is a JSON object mapping random tokens of at least 32 characters to principal UUIDs. Generate values locally with a cryptographically secure generator such as Python's `secrets.token_urlsafe(48)`. Keep the environment value in a local secret manager or deployment secret store; never commit it or log it. The application stores only SHA-256 token digests in its in-memory registry and compares presented digests with `hmac.compare_digest`.

This static registry is a small local bootstrap for the first authorization boundary. It has no token refresh/revocation endpoint, user lifecycle, OIDC/JWT validation, or distributed key rotation. All application instances must be configured consistently. Replace it with a selected identity provider before a multi-user deployment.

## Ownership migration

The migration adds a nullable `owner_id` and index without deleting or rewriting existing repository records. New API-created repositories always have an owner. Legacy rows with `owner_id IS NULL` are not reachable through owner-scoped API routes; an administrator must deliberately assign them before use. The public response schema does not expose the owner UUID.

## Remaining security boundaries

Authentication and owner checks currently cover repository/revision HTTP CRUD only. Ingestion, background jobs, retrieval, caches, MCP, and future integrations do not have authorization adapters yet. Keep the server on loopback until every exposed path enforces identity and resource ownership. The API token registry is not a substitute for TLS, rate limiting, audit logging, CSRF protection for browser sessions, or deployment secret management.

## Verification

Three new API tests cover unauthenticated/invalid tokens, fail-closed behavior without token configuration, and cross-principal repository/revision access. The full suite passes: 60 tests and 9 subtests. The migration is also verified against an existing schema containing an unowned repository row.

## Learning check with model answers

**Why hash bearer tokens in memory?** It avoids retaining the reusable raw credential in the registry object while preserving a fixed-length value for constant-time comparison. This does not replace secret-manager protection for the environment value.

**Why return 404 for another owner's repository?** It avoids revealing whether a resource exists to an unauthorized principal.

**Why is `owner_id` nullable in the migration?** Existing data has no ownership information. A nullable additive migration preserves those rows without assigning them to an arbitrary principal; they remain inaccessible until explicitly reviewed and assigned.

**Why does missing token configuration return 503?** The service cannot satisfy its authentication requirement because it has no configured credentials. It must not silently expose protected routes.

**Scenario: a principal guesses a valid repository UUID and requests a revision. What happens?** The API first scopes the repository lookup by principal. If ownership does not match, it returns 404 before reading or writing revision data.

**Implementation challenge: what must change before adding authenticated ingestion jobs?** Carry the principal/owner through job creation and execution, re-check authorization when a worker loads the repository, scope every cache and retrieval key by owner/repository/revision, and test that forged job IDs cannot cross owners.

## Stage 9b: persistence authorization boundary

Revision persistence now receives the principal's owner UUID. `create_revision` checks ownership before looking up or inserting a revision; `get_revision` joins through the parent repository and includes the owner predicate in its query. Both helpers require an owner argument, so callers cannot accidentally use these revision operations without specifying the principal context.

This duplicates route-level checks intentionally. The route check gives HTTP callers a consistent 404 for unknown or inaccessible repositories. The persistence check protects the data boundary if a future route omits that pre-check. An unauthorized create returns no result and inserts no row; an unauthorized read returns no record.

One focused regression test covers unauthorized create/read and confirms that authorized creation and retrieval still work. The full suite passes with 61 tests and 9 subtests. This protects repository/revision persistence only; ingestion, workers, retrieval, caches, and integrations still need explicit owner-aware boundaries before they are exposed.
