# ADR 0004: Read-only GitHub PR review with a pluggable summary provider

- **Status:** Accepted
- **Decision date:** 2026-12-16
- **Decision owners:** Project owner

## Context

ChangeGuard compared two locally registered revisions but could not review a real pull request. Running it required a manual clone, a checkout of each revision, and API calls. The next roadmap step is evaluation on real repositories, which needs a repeatable way to analyze public pull requests. A generated reviewer summary was also requested, using a model provider the owner selects.

## Decision

1. **Read-only GitHub access.** Read pull request metadata from the REST API and fetch the base and head commits (`refs/pull/<n>/head`) into a local bare Git cache. Never post comments, statuses, or reviews.
2. **Merge base as the comparison base.** Compare the merge base of the PR base and head with the PR head, matching the diff GitHub shows.
3. **Snapshots from the Git object store.** Read allowlisted blobs with `git cat-file --batch` from the bare cache. No working tree, checkout, filters, or hooks are involved. Every blob is re-hashed against its object ID.
4. **Review test-case documents.** Write one deterministic Markdown document per PR to `tests/local/changeguard-test/`, versioned with the project as an internal review record.
5. **Pluggable summary provider.** Define one provider interface. Claude (`claude-opus-5-5` via the Anthropic SDK, JSON-schema output, server-side refusal fallback) is the default; a deterministic offline provider needs no network or credentials.

## Alternatives considered

- **Post PR review comments:** the most visible integration, but it needs write permissions, an audit trail, and per-comment approval. Deferred.
- **Working-tree checkouts per revision:** reuses the existing verifier, but mutates a checkout and serializes base/head analysis. The object store gives the same bytes without either cost.
- **GitHub's diff API instead of Git:** less data to transfer, but provides patches rather than complete revisions. Import, call, and route evidence needs whole-revision graphs.
- **An OpenAI-compatible abstraction for local models:** broad compatibility, but couples the interface to another vendor's API shape. A second adapter can be added behind the same provider interface if needed.

## Consequences

- Reviews of public repositories need no credentials; private repositories need a read-only token in `GITHUB_TOKEN` (passed to Git through environment configuration, never argv).
- The Git cache grows with repository history. It lives outside the project by default (`~/.cache/engineering-intelligence/git`).
- Review documents contain paths, declaration names, and line numbers from the analyzed repository. Generate them only where that metadata may be shared.
- The Claude provider sends evidence metadata and the PR title to Anthropic. It never sends file contents. Summary citations are checked against the cases that were sent.
- The generated summary is a hypothesis. The static evidence and test cases remain the authoritative output.

## Revisit when

Posting to GitHub is requested (needs write scopes, approval flow, and audit log), repositories are too large for full-history fetches, or summary quality is measured on a labeled PR set.
