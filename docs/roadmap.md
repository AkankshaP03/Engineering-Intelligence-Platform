# Learning and Implementation Roadmap

Each stage should include focused tests, documentation that matches actual behavior, a reviewed diff, and a suggested commit message. Ask for approval before creating a local commit; the user pushes manually. The user reviews understanding at major concept boundaries.

| Stage | Concepts | Expected outcome | Definition of done |
|---|---|---|---|
| 0. Setup | Git boundaries, requirements, modular monolith, ADRs | Isolated project repository and project guidance | Architecture baseline documented; initial files reviewed and committed |
| 1. API and domain model | FastAPI, validation, revisions, migrations | Minimal API and repository/revision records | API can create and retrieve repository/revision records |
| 2. Safe ingestion | File filters, path safety, deterministic snapshots | Fixture-based repository ingestion | Tests prove filesystem scope and repeatability |
| 3. Parsing | AST/tree-sitter, symbols, source ranges, provenance | One language parser | Golden fixtures produce stable symbols and source locations |
| 4. Lexical baseline | Tokenization, BM25, ranking metrics | Search service and labeled cases | Reproducible lexical retrieval baseline |
| 5. Retrieval comparison | Dense search, hybrid retrieval, RRF, reranking | Comparable retrieval experiments | Methods evaluated on the same cases with quality and latency metrics |
| 6. Shared code graph | Typed symbols/edges, traversal, confidence | Revision-aware code evidence | Relationship evidence and uncertainty are visible |
| 7. First integrated workflow | Diff mapping, changed symbols, callers/tests/APIs/docs | ChangeGuard report over RepoGraph evidence | Fixture pull requests produce expected evidence-backed reports |
| 8. RepoGraph Q&A | Context construction, citations, provider boundary | Source-grounded question answering | Citations resolve to the correct revision and lines, or insufficiency is stated |
| 9. RootCause integration | Event normalization, timelines, incident retrieval | Incident workflow linked to code revisions and evidence | Replayable incidents yield evidence-linked hypotheses |
| 10. Hardening | Authorization, retries, observability, deployment | Production-oriented operations | Setup, failure handling, and checks are documented and repeatable |

The order is intentional: build one shared code evidence foundation, prove it through an integrated ChangeGuard slice, then add RepoGraph Q&A and RootCause event correlation. The outcome remains one product with three connected workflows.
