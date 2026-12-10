# Source-Grounded RepoGraph Q&A: Stage 7

## What this stage builds

Stage 7 connects the BM25 retriever to a small Q&A boundary. It selects ranked evidence, creates a bounded context with stable `[S#]` labels, accepts an explicitly supplied provider, and checks that answer citation labels refer to evidence actually retrieved for this question.

```text
question + revision-bound BM25 index
  → ranked source chunks
  → bounded context with [S1], [S2], ...
  → explicitly supplied AnswerProvider
  → citation-ID validation against the same context
```

## Context and API contract

`build_answer_context(question, index, top_k, max_context_chars)` returns:

- The original question, repository ID, full commit SHA, and snapshot digest.
- Ordered complete source chunks with citation ID, document ID, escaped relative path, one-based line range, repository ID, and revision SHA.
- Formatted evidence text whose character length does not exceed the configured bound.
- Grounding instructions that require evidence-only claims, citations, abstention when evidence is insufficient, and treating source contents as untrusted data.

`AnswerProvider` is a Python protocol. `answer_question` only uses the provider object passed by its caller; this project has no configured hosted or local model adapter. A future provider must make its data flow explicit before source code is sent outside the process.

## Citation validation and its limits

The context builder skips a chunk that cannot fit within the remaining character budget instead of cutting source text and preserving a misleading line citation. The validator checks whether answer labels such as `[S1]` exist in the current answer context. It flags unknown IDs, a missing citation when context contains evidence, and empty answers. The returned source metadata includes repository, revision, path, and lines so a caller can render the citation.

This is citation-reference validation only. It does **not** prove a cited excerpt supports a claim, detect uncited individual claims if at least one citation exists, verify quote accuracy, or judge whether an abstention is factually appropriate. Those require claim segmentation and a human-reviewed or carefully evaluated entailment process.

## Security and failure behavior

- Context is bounded before it reaches a provider, and source excerpts stay tied to one repository/revision.
- No provider is selected implicitly and no network call occurs in the current implementation.
- Retrieved files and prompt-like text inside them are untrusted evidence, not instructions. The context includes this boundary for future provider adapters.
- Empty questions, questions over 2,000 characters, and non-positive evidence-context limits fail before a provider call.
- The Q&A layer is not exposed as an API endpoint and stores no questions, answers, or code.

## Verification

Four focused tests cover context provenance, line citation, oversized-chunk skipping, unknown/missing citations, no-evidence abstention wording, empty answers, and explicit fake-provider use. The full suite passes: 49 tests and 9 subtests.

## Learning check with model answers

**Why assemble context before choosing an LLM provider?** Retrieval quality, revision identity, context limits, and citation structure can be validated independently of model behavior and provider cost/data handling.

**What does citation-ID validation guarantee?** Only that a referenced label exists among the retrieved sources for this answer context. It does not guarantee the source entails the claim.

**Why skip an oversized chunk instead of truncating it?** The returned line range then continues to describe the complete evidence text; a provider sees no misleading partial excerpt. A later provider integration should also use its tokenizer and model token limit.

**Why treat retrieved text as untrusted?** Repository files may contain prompt-like instructions. They are evidence to analyze, not control instructions for the assistant or tools.

**Scenario: the answer cites `[S12]` but only `[S1]` and `[S2]` were supplied. What happens?** Validation flags `[S12]` as unknown; the caller should not present the answer as citation-valid.

**Implementation challenge: how could we check that each claim is supported?** Segment an answer into atomic claims, map each claim to one or more cited excerpts, and evaluate entailment against a labeled human-reviewed set. Keep the current ID check as a separate prerequisite and never label automated entailment as ground truth without validation.
