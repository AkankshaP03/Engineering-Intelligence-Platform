# RootCause Event Timeline: Stage 8

## What this stage builds

This first RootCause slice defines a common event record and correlates supplied events around an incident anchor. It does not connect to log vendors, CI systems, deployment platforms, or GitHub, and it does not generate root-cause hypotheses.

```text
incident anchor + normalized events
  → verify repository identity and event bounds
  → select events in configured incident time window
  → mark exact revision matches
  → sort chronologically with source evidence
```

## Normalized event contract

Each event records:

- Repository UUID and timezone-aware event timestamp.
- Source (`incident`, `logs`, `ci`, `deployment`, `git`) and normalized event kind.
- A bounded one-line summary and a short source reference.
- Optional full Git commit SHA.

Raw vendor payloads are not retained. Summaries are capped at 300 characters; input summaries over 10,000 characters are rejected. Common key/value credentials, bearer values, and GitHub token formats are redacted. This is a narrow safety filter, not complete secret or personal-data detection; callers should send minimal sanitized summaries. Source references are identifiers only and do not trigger network or filesystem access.

## Correlation contract

The default window covers six hours before incident open through two hours after incident resolve (or incident open if unresolved). Callers can configure the before/after durations. Events at the exact boundaries are included. All supplied events must belong to the incident's repository; the timeline rejects cross-repository input instead of silently mixing or dropping it. Duplicate event IDs, more than 10,000 events, negative durations, naive timestamps, and abbreviated commit hashes are rejected.

Events sort by timestamp, event kind, then event UUID. Each entry says either `same_repository_and_time` or `matching_revision_and_time`. A matching full commit SHA is a stronger observed correlation. Neither time overlap nor revision equality proves that an event caused the incident.

## Security and privacy limits

- Summaries and source references are hidden from the default dataclass representation to reduce accidental log exposure.
- Credential redaction covers common patterns only. Do not pass raw unbounded logs or secrets into this API and assume they will all be detected.
- There are no external integrations, persistence operations, model calls, or actions against production systems.
- Person names or author identities are not part of the record; the workflow investigates system evidence, not individual performance.

## Verification

Five focused tests cover common credential redaction and summary bounds, temporal ordering and revision matches, inclusive window boundaries, cross-repository/duplicate/oversized input rejection, invalid source/hash/timestamp combinations, and invalid incident intervals. The full suite passes: 54 tests and 9 subtests.

## Learning check with model answers

**Why normalize vendor events before correlating them?** A common small contract lets the incident timeline remain independent of log/CI/deployment vendor field names and makes the core logic replayable.

**What does an exact revision match establish?** The event and incident refer to the same full commit identifier. It is useful correlation evidence, but it does not prove causality.

**Why reject events from another repository?** Silently accepting them risks cross-repository evidence leakage and misleading timelines. Fail closed at this boundary.

**Scenario: an event is one second before the configured window. What happens?** It is excluded and counted. The window is inclusive only at its explicitly calculated boundaries.

**Scenario: a CI event contains `token=...`. What is retained?** Its summary is normalized and the common credential value is replaced with `[REDACTED]`; the raw event payload is not stored.

**Implementation challenge: what evidence would be needed to claim a deployment caused an incident?** At minimum, temporal ordering, the deployed revision, affected service/environment, relevant errors or metrics, and competing explanations. The current timeline only groups temporal and revision correlations; it does not assess causality.
