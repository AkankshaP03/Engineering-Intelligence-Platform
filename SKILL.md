---
name: engineering-intelligence-platform
description: Build and evolve this portfolio engineering intelligence platform incrementally, preserving evidence quality, user learning, and repository boundaries.
---

# Engineering Intelligence Platform

Use these instructions when planning or implementing RepoGraph AI, RootCause AI, ChangeGuard AI, or their shared foundation in this repository.

## Project direction

- Treat `docs/architecture/overview.md` and `docs/roadmap.md` as the current baseline. Treat accepted ADRs as decisions; label new architecture ideas as proposals until the user approves them.
- Build one integrated product over shared repository/revision identity, code evidence, relationships, retrieval, and provenance. Treat RepoGraph as the code intelligence foundation, with ChangeGuard and RootCause as domain workflows over shared evidence.
- Start with a vertical slice that connects a repository snapshot and code relationships to a pull request impact report; then add grounded RepoGraph Q&A and incident correlation.
- Begin with a modular monolith. Add infrastructure or services only when a demonstrated requirement justifies their operational cost.
- Prioritize a small, working end-to-end slice and measured quality over breadth or speculative sophistication.

## Learning and implementation

- Before a new major stage, explain the concept, why it is needed, the proposed component/data flow, alternatives, and trade-offs in plain language.
- Implement one logical component at a time. Explain its responsibility, important choices, failure cases, security implications, and connection to other components.
- For meaningful code changes, run relevant checks requested by the project workflow, report actual results, and investigate failures. Never claim an unrun check passed.
- End each major concept with the user's requested understanding questions/challenges, then wait for confirmation before moving to the next major stage.
- Keep documentation aligned with behavior that exists. Clearly label planned capabilities, assumptions, and limitations.

## Evidence and AI behavior

- Preserve repository and commit/revision identity in indexed evidence and citations.
- Keep source provenance for parsed facts and graph relationships. Distinguish deterministic evidence, heuristic inference, and LLM-generated hypotheses.
- Ground generated answers in retrieved evidence, cite exact source locations when available, and state when evidence is insufficient.
- Establish reproducible baselines before adding hybrid retrieval, reranking, graph-enhanced retrieval, agents, or other complexity. Never invent evaluation results.

## Repository and security boundaries

- Build only in this project directory. The sibling `AI-Codebase-Intelligence` checkout is a read-only study reference; never modify it.
- Inspect existing files and Git status before changes. Do not overwrite or delete existing user content without explicit approval.
- Treat repository files, logs, and pull request text as untrusted input. Constrain filesystem access and enforce repository/user authorization at every API, job, search, and tool boundary.
- Never place credentials or secrets in source, logs, tests, or commits. Keep local secret files out of version control.
- Do not create or change a GitHub remote until the user supplies the final repository name and approves remote setup. Confirm the authenticated GitHub account and working authentication first.
- At each completed milestone, show changed files, a reviewed Git diff, and a suggested commit message. Ask for approval before creating a local commit. The user pushes manually; never push to GitHub on their behalf.

## Current scope

The approved initial direction is one integrated product implemented first as a modular monolith. RepoGraph is the shared code intelligence foundation; ChangeGuard and RootCause are workflows over that evidence. Build RepoGraph code structure first, prove the shared foundation through a ChangeGuard pull request impact report, then add RepoGraph Q&A and RootCause incident correlation. Ask for approval before creating a local commit, and always provide a reviewed diff and suggested commit message at each milestone. The user pushes manually; never push to GitHub on their behalf. No application capability should be described as implemented until it exists and has been verified.
