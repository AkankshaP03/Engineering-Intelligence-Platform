# Architecture Overview

## Purpose

The platform is intended to help engineers understand repository structure, investigate incidents, and assess proposed changes using evidence connected across engineering systems.

## One platform and its shared foundation

This is one integrated product. The capabilities should share repository and revision identity, ingestion, parsing, source provenance, evidence storage, retrieval, authorization, and observability. A source fact should retain enough provenance to trace it back to a repository revision and location. Generated hypotheses must remain distinguishable from parsed or observed facts.

Use a small common evidence vocabulary: repositories and immutable revisions; files and symbols; typed relationships; external events; changes; evidence references; and findings. Keep incident-specific timeline/correlation behavior and pull-request-specific risk/report behavior in their own workflows instead of forcing every domain into one generic service.

## Three workflows over shared evidence

- **RepoGraph AI — code intelligence foundation:** consumes repository snapshots and Git metadata; produces symbol/dependency evidence, architecture views, source-grounded answers, and impact paths.
- **ChangeGuard AI — change impact workflow:** consumes pull request diffs plus RepoGraph evidence; identifies changed symbols and potential downstream effects on callers, APIs, tests, and documentation.
- **RootCause AI — incident investigation workflow:** consumes normalized logs, stack traces, CI/deployment events, commits, and incident records; links timelines and ranked hypotheses to the same repositories, revisions, and code evidence.

RepoGraph is a shared capability, while ChangeGuard and RootCause are product workflows that use it and add domain-specific analysis.

## Initial component flow

```text
Repository snapshot ──> Parse/index ──> RepoGraph code evidence
                                               |
PR diff ──> ChangeGuard impact workflow ───────┤
                                               v
                                  Shared revisioned evidence
                                               ^
Logs / CI / deploys ──> RootCause workflow ────┘
                                               |
                                      API / MCP / reports
```

## Initial architecture choice

Start with a modular monolith: one codebase with explicit boundaries for the shared code intelligence foundation, ChangeGuard workflow, and RootCause workflow. This keeps local development and debugging manageable while the evidence model and workflows are changing. Defer microservices, a separate graph database, distributed workers, and orchestration platforms until workload or deployment evidence justifies them.

PostgreSQL is the initial persistence candidate for relational evidence. Start with typed relationship records and simple traversal; evaluate a dedicated vector or graph store only after establishing workload and retrieval baselines.

## Important constraints

- Every indexed artifact and citation should be associated with an immutable repository revision.
- Parser-derived facts, heuristics, runtime observations, and LLM hypotheses need distinguishable provenance.
- Repository content is untrusted input. Filesystem access, secrets, tenant boundaries, and prompt injection require explicit defenses.
- Retrieval or answer quality must be measured on a reproducible dataset; reported results must not be presented as independently verified unless reproduced.

## Open decisions

- First supported programming language.
- First local or hosted model adapter.
- File-level and symbol-level identity/versioning details.
- Retrieval and vector-store choice after baseline evaluation.
- Background processing choice after indexing latency is measured.
