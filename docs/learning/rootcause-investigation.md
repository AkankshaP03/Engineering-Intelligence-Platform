# RootCause Investigation: Stage 8b

## What this slice adds

This increment adds two deterministic investigation aids over normalized incident records:

1. Retrieve earlier incidents from the same repository using weighted lexical Jaccard overlap of incident titles and log/CI/deployment summaries.
2. Rank pre-incident deployment events as candidates to inspect, favoring an exact full-SHA match to the incident revision.

The result is an evidence-backed investigation report, not an automated causal finding.

```text
current incident + normalized events + earlier incident history
  → verify one repository and exclude future incidents
  → rank similar incidents from shared terms/event kinds/revision metadata
  → build current incident timeline
  → rank pre-incident deployment hypotheses with supporting event IDs
  → return report with conclusion = no_cause_asserted
```

## Similar-incident ranking

The query uses incident title and normalized event summaries. Historical documents use incident title and summaries from log errors, CI failures, and deployments. Generic stopwords are removed. Weighted Jaccard overlap is:

`sum(min(query_term_count, history_term_count)) / sum(max(query_term_count, history_term_count))`

Only prior incidents from the same repository with a nonzero overlap are returned. Future incidents and the current incident itself are excluded. Results expose the shared terms, matching event kinds and event IDs, revision-match status, and overlap score. The score is a deterministic ranking signal; it is not a probability or confidence in a shared cause.

This baseline is intentionally lexical. It does not compare stack traces semantically, normalize error codes, or infer that two incidents share a root cause.

## Deployment hypotheses

For each deployment in the current incident timeline that happened before incident opening, the report produces a candidate to inspect. Candidates with the incident's exact full commit SHA rank before candidates without a match. Each result identifies its deployment event, reference, timestamp, elapsed time before the incident, and revision-match status.

Each hypothesis includes one supporting event ID. Counterevidence is explicitly marked `not_evaluated`, and the report conclusion is `no_cause_asserted`. The implementation does not score probability, assert blame, or claim causality.

## Boundaries

- History is supplied in memory; no database lookup or durable incident store exists.
- Search rejects mixed-repository history and duplicate incident IDs; it ignores incidents at or after the current incident's open time.
- At most 500 historical cases are ranked. Each historical incident remains subject to the 10,000-event timeline bound.
- Only normalized summaries, event IDs, source references, timestamps, and revision IDs are used. Raw logs are not introduced.
- Vendor-specific ingestion, event deduplication across systems, broader counterevidence evaluation, and historical incident API endpoints remain future work.

## Verification

Three tests replay `tests/fixtures/rootcause_investigation.json` to check similar-incident order, shared evidence, same-revision match, deployment candidate ordering/metadata, the no-cause conclusion, future-case exclusion, and cross-repository rejection. Full suite: 57 tests and 9 subtests.

## Learning check with model answers

**What does lexical similarity establish?** Only that the normalized titles and selected event summaries share terms. It is a search aid, not evidence that two incidents have the same root cause.

**Why exclude incidents that opened after the current incident?** They are not historical evidence available at investigation time; including them would leak future information into the ranking.

**Why rank an exact revision match higher?** It creates a specific, auditable connection between the incident and a deployment revision. It still does not establish that the deployment caused the incident.

**Why mark counterevidence as not evaluated?** The current rule only surfaces deployments before incident opening. It has no reliable rule for proving or disproving them, so an empty counterevidence set must not look like confirmation.

**Scenario: a prior incident has identical error words but a different repository ID. What happens?** It is rejected from this search rather than returned, preventing cross-repository evidence mixing.

**Implementation challenge: how would you add useful counterevidence?** Define and label concrete signals first, such as a rollback followed by continued errors or an unaffected control service. Keep each signal tied to source events and test both supporting and contradicting examples before changing candidate ranking.
