---
name: engineering-intelligence-platform
description: Build and evolve this portfolio engineering intelligence platform incrementally, preserving evidence quality, user learning, and repository boundaries.
---

# Engineering Intelligence Platform

Use these instructions when planning or implementing RepoGraph AI, RootCause AI, ChangeGuard AI, or their shared foundation in this repository.

## Product and architecture

- Treat this as one integrated product with three connected workflows, not three separate applications.
- RepoGraph is the shared code intelligence foundation. ChangeGuard uses its code/revision evidence for pull request impact analysis. RootCause links incident and operational evidence to the same code and revisions.
- Begin with a modular monolith. Keep shared evidence services and domain-specific workflows clearly separated.
- Follow the accepted ADRs in docs/adr/. Label new architecture choices as proposals until the user approves them.
- Build a narrow end-to-end slice and measure its quality before adding infrastructure or broadening scope.

## Learning and implementation

- Before each major stage, explain the concept, why it is needed, data flow, alternatives, and trade-offs in plain language.
- Implement one logical component at a time. Explain its responsibility, design choices, failure cases, security implications, and connections to other components.
- Run relevant tests and checks for meaningful implementation changes. Report actual results and investigate failures; never claim an unrun check passed.
- End each major concept with the requested understanding questions and practical challenge. Wait for the user's confirmation before starting the next major stage.
- Keep documentation aligned with verified behavior. Mark planned capabilities, assumptions, and limitations clearly.

## Evidence and AI behavior

- Preserve repository and immutable commit/revision identity in indexed evidence and citations.
- Keep provenance for parsed facts and graph relationships. Distinguish parser facts, heuristics, runtime observations, and LLM-generated hypotheses.
- Ground generated answers in retrieved evidence, cite exact source locations when available, and state when evidence is insufficient.
- Establish reproducible baselines before adding hybrid retrieval, reranking, graph-enhanced retrieval, or agents. Never invent evaluation results.

## Repository and security boundaries

- Build only in this project directory. The sibling AI-Codebase-Intelligence checkout is a read-only study reference.
- Inspect existing files and Git status before changes. Do not overwrite or delete existing user content without explicit approval.
- Treat repository files, logs, and pull request text as untrusted input. Constrain filesystem access and enforce repository/user authorization at every API, job, search, and tool boundary.
- Never put credentials or secrets in source, logs, tests, or commits. Keep local secret files out of version control.
- Do not change the GitHub remote. The user handles GitHub pushes manually.
- At each milestone, show changed files and the reviewed diff, suggest a commit message, and ask before creating a local commit. Never push to GitHub on the user's behalf.

## Current state

The current code includes only shared Repository and Revision domain records with standard-library tests. Do not describe the HTTP API, persistence, or any product workflow as implemented until it exists and has been verified.
