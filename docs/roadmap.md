# Learning and Implementation Roadmap

Each stage should include focused tests, documentation that matches actual behavior, a reviewed diff, and a suggested commit message. Ask for approval before creating a local commit; the user pushes manually. Record learning explanations and model answers in project documentation and the Notion register so implementation does not depend on a quiz response.

| Stage name | Description | Expected output | Test cases passed / failed | Fixes | Further updates |
|---|---|---|---|---|---|
| 0. Project baseline | Product scope, Git boundaries, modular monolith, initial ADRs | README, SKILL, architecture overview, roadmap | N/A — documentation milestone | Recreated project docs after initial reset | Committed/pushed in `97d7b78` |
| 1a. Shared domain | Repository/revision identity, invariants, immutability | Repository and Revision domain records | 10 passed / 0 failed | Full SHA validation, aware timestamps, immutable records | Committed/pushed in `97d7b78` |
| 1b. API and persistence | FastAPI/Pydantic contracts, SQLAlchemy, Alembic, idempotency | Create/read endpoints and relational schema | 7 added pass / 0 fail; 17 pass + 9 subtests cumulative | New revision `201`, duplicate `200`; reject bad hashes before persistence | Committed by user in `1674b50`; SQLite migration verified |
| 2. Safe ingestion | Filesystem boundaries, symlinks, file filtering, bounded deterministic snapshots | In-memory `RepositorySnapshot` | 7 added pass / 0 fail; 24 pass + 9 subtests cumulative | Added file/entry/byte limits; symlinks and common secret-like filenames excluded | Committed/pushed by user in `90f10c0`; `.gitignore` remains future work; Stage 4 verifies revision binding |
| 3. Python AST parsing | AST traversal, qualified names, decorators, imports, source ranges, error isolation | Parsed modules, class/function symbols, import records, diagnostics | 4 added pass / 0 fail; 28 pass + 9 subtests cumulative | No failing cases in the current fixture suite | Committed/pushed by user in `88a4822`; `.py` and `.pyi` only |
| 4. Revision-aware import graph | Commit-bound snapshots, Git blob verification, module import resolution, evidence provenance | Repository/revision-scoped modules and typed import edges | 8 added pass / 0 fail; 36 pass + 9 subtests cumulative | Corrected fixtures for cross-repository and second-commit scenarios; implementation fails closed on content mismatch | Implemented in working tree; no call graph or persistence yet |
| 5. ChangeGuard slice | Diffs, changed symbols, callers/tests/APIs/docs | Deterministic PR impact report | Not run | Not started | Verify against a fixture PR and expected impact paths |
| 6. Retrieval baseline | BM25, tokenization, ranking metrics | Reproducible lexical baseline | Not run | Not started | Create labeled queries and expected source evidence |
| 7. RepoGraph Q&A | Context construction, citations, provider boundary | Source-grounded answers | Not run | Not started | Add only after retrieval and citation checks exist |
| 8. RootCause integration | Event normalization, timelines, incident retrieval | Evidence-linked incident hypotheses | Not run | Not started | Replay fixtures; separate facts from hypotheses |
| 9. Hardening | Auth, retries, observability, deployment | Production-oriented operations | Not run | Not started | Add controls at each API, job, retrieval, and integration boundary |

Test counts are recorded at the time each stage was verified. Each new milestone should update its row with actual pass/fail results, fixes made, and follow-up work. Retrieval and LLM work follows the deterministic ChangeGuard slice so graph evidence is useful independently of generation.
