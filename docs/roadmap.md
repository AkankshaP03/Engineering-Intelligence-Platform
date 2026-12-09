# Learning and Implementation Roadmap

Each stage should include focused tests, documentation that matches actual behavior, a reviewed diff, and a suggested commit message. Ask for approval before creating a local commit; the user pushes manually. Record learning explanations and model answers in project documentation and the Notion register so implementation does not depend on a quiz response. Stage 1b is committed as `1674b50`.

| Stage | Concepts | Expected outcome | Definition of done |
|---|---|---|---|
| 0. Project baseline | Git boundaries, scope, modular monolith, ADRs | README, skill, architecture and roadmap docs | Docs reviewed; status accurately distinguishes implemented and planned work |
| 1a. Shared domain | Repository/revision identity, invariants, immutability | Repository and Revision domain records | Domain tests cover valid/invalid IDs, names, and timestamps |
| 1b. API and persistence | FastAPI, Pydantic, SQLAlchemy, Alembic, idempotency | Repository/revision API and persistence adapter | API create/read flows and migration are verified; integration tests pass |
| 2. Safe ingestion | File filtering, symlinks, resource bounds, deterministic snapshots | Fixture-based in-process repository snapshots | Tests prove filtering, symlink skipping, resource limits, and repeatability |
| 3. Parsing | AST/tree-sitter, symbols, source ranges, provenance | One language parser | Golden fixtures produce stable symbols and locations |
| 4. Shared code graph | Typed relationships, traversal, confidence | Revision-aware code evidence | Relationship evidence and uncertainty are visible |
| 5. ChangeGuard slice | Diffs, changed symbols, callers/tests/APIs/docs | Deterministic PR impact report | Fixture PR produces expected evidence-backed report |
| 6. Retrieval baseline | BM25/tokenization, dense search, ranking metrics | Reproducible retrieval evaluation | Methods compare on the same labeled cases |
| 7. RepoGraph Q&A | Context construction, citations, provider boundary | Source-grounded question answering | Citations resolve to the correct revision and lines, or insufficiency is stated |
| 8. RootCause integration | Event normalization, timelines, incident retrieval | Incident workflow linked to code revisions | Replayable incidents yield evidence-linked hypotheses |
| 9. Hardening | Authorization, retries, observability, deployment | Production-oriented operations | Setup, failure handling, and checks are documented and repeatable |

Stage 2 is implemented in the working tree for review. The ordering builds and validates the shared foundation before expanding the product surface. Retrieval and LLM work follows the deterministic ChangeGuard slice so graph evidence is useful independently of generation.
