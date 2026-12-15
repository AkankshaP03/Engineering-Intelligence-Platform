# Stages 37–38: Read-only GitHub PR review and reviewer summaries

## Concept

A reviewer wants to know, for one pull request, what to verify before merging: which tests to run, which API routes to exercise, which documents may be stale, and which changed code has no test link at all. ChangeGuard already produced that evidence for two local revisions. These stages connect it to real pull requests and turn the evidence into a checklist a person can work through.

## Data flow

1. `fetch_pull_request` reads `GET /repos/{owner}/{repo}/pulls/{n}`: base SHA, head SHA, base branch, a sanitized title. The response is size-bounded, SHAs are validated, and the base repository must match the request.
2. `fetch_pull_request_commits` fetches `refs/pull/<n>/head` and the base SHA into `<cache>/<owner>__<repo>.git` (bare, no checkout). It then checks that the fetched head equals the API's head SHA, so a push during analysis fails rather than reporting on the wrong commit.
3. `merge_base` picks the comparison base. Using the base branch tip instead would attribute later `main` commits to the PR.
4. `snapshot_git_commit` reads the commit tree with `git ls-tree -r -l`, enforces size limits from the listed blob sizes *before* reading content, reads blobs with one `git cat-file --batch`, and re-hashes each blob.
5. Parsing, graph building, and `compare_graphs` are unchanged.
6. `build_review_test_cases` turns the report into numbered cases: one per test file (strongest signal first), one per changed API route, one per document, and one per changed top-level declaration with no static test link.
7. A summary provider (Claude by default, or offline) writes a short risk summary that must cite case IDs. `summarize` drops unknown IDs and counts uncited risks.
8. `render_review_document` writes deterministic Markdown to `tests/local/changeguard-test/`.

## Design choices

- **Object store instead of checkout.** No working-tree mutation, no filters or hooks, both revisions available at once. The working-tree verifier remains for the authenticated API path; a test proves both produce the same snapshot digest.
- **Test cases, not raw evidence lists.** Reviewers act on "run this file" or "exercise this route". The raw evidence stays attached to each case.
- **Coverage gaps as first-class cases.** The absence of a static test link is useful review information. It is labeled as absence of evidence, not absence of tests.
- **Summary cites case IDs.** The evidence pack labels every item, so citations can be checked mechanically. The summary cannot introduce facts the evidence does not contain without that being visible.
- **`src/` layout resolution.** The first real-PR run (`psf/requests#7502`) missed the PR's own test file because `src/requests/models.py` was named `src.requests.models`. When `src/` has no `__init__.py`, modules under it are now also importable without the prefix. Repositories where `src` is a real package are unchanged.

## Security

- No GitHub writes. The only remote accepted by the fetcher is `https://github.com/...` (tests may opt into a local path). Fetches use `--no-tags`, `--no-recurse-submodules`, an allowlist of protocols, and the same Git environment isolation as ingestion.
- `GITHUB_TOKEN` is read from the environment only and passed to Git through `GIT_CONFIG_*` environment variables, so it never appears in a process argument list or shell history.
- PR titles are reduced to one bounded line, escaped in Markdown, and marked `title_untrusted` in the model input. The system prompt tells the model to treat all paths, names, and titles as data.
- The model receives metadata only: paths, declaration names, line numbers, signal labels, counts. No file contents are sent.

## Verification

- `tests/test_pr_review.py`: 13 tests. They cover metadata parsing and rejection paths with a fake transport, the remote allowlist, fetch from a local remote with a simulated `refs/pull/7/head`, merge-base selection when `main` has moved, object-store/working-tree snapshot equality, a moved-head failure, derivation of test/API/doc/gap cases, deterministic rendering with escaping, the CLI write path, offline summaries, citation filtering, and the Claude adapter request shape and failure handling with a fake client.
- `tests/test_revision_graph.py`: `src/` layout resolution.
- Full suite: 104 passed, 25 subtests passed, 0 failed. ChangeGuard golden capture: all 22 earlier reports unchanged.
- Real run: `psf/requests#7502` with the offline provider (`tests/local/changeguard-test/psf-requests-pr-7502.md`). The Claude provider has not been run against the live API in this stage.

## Learning check (model answers)

1. **Why compare against the merge base rather than the PR's base SHA?** The base branch can move after the PR branched. Comparing with its tip would include unrelated `main` changes; GitHub's PR diff uses the merge base too.
2. **What stops a large repository from exhausting memory during object reads?** `ls-tree -l` gives blob sizes, so per-file and total limits are enforced before any blob is read, and the batch output is bounded by that total.
3. **Why does the fetched head have to match the API head?** The API call and the fetch happen at different times. A mismatch means the PR changed, and the report would describe a commit the API metadata does not.
4. **What does a coverage-gap case claim?** Only that no static import/call link from a recognized test reached the declaration. Tests that use attribute calls, fixtures, or dynamic dispatch may still cover it.
5. **How are fabricated citations handled?** Unknown case IDs are removed from each risk and listed in the document's citation check line; risks left without valid citations are counted.
