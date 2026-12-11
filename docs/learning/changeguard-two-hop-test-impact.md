# Stage 19: Two-intermediate test-call impact

## Concept and data flow

Stage 19 adds a separate static signal for a recognized Python test that calls an imported top-level function, which calls a second imported top-level function, which calls an imported changed top-level function. The path is test → first intermediate → second intermediate → changed function. The existing direct-call and one-intermediate signals remain independently available.

The comparison walks already parsed, revision-bound import edges and imported simple-name calls. Each candidate retains the test path, both intermediate module/symbol identities, changed module/symbol identity, and import/call line numbers for both base and head. The authenticated ChangeGuard API returns this in its own `test_call_two_hop_candidates` field and applies the existing per-list response limit.

No repository code is executed. A candidate is evidence of a statically resolved call path, not proof that the test executes, asserts the changed behavior, or provides coverage. The rule only recognizes top-level functions, simple-name imported calls, and exactly two intermediate functions. It can miss methods, attributes, dynamic dispatch, unresolved imports, and longer paths. Shadowed calls are excluded using the parser's conservative scope annotations.

## Why this stage

The Stage 17 corpus had one labeled test whose path had two intermediate functions. The one-hop rule missed it. Extending path depth is useful only if the extra evidence remains reviewable and its incremental precision/recall is reported separately. This stage therefore keeps the two-hop metric separate and adds it to the combined candidate union without replacing prior results.

Alternative: increase the one-hop limit generically. That would blur the evidence shape and make path provenance harder to interpret. The explicit two-hop record is more verbose, but lets reviewers see both intermediate calls and compare depth-specific quality.

## Evaluation

The synthetic three-repository, nine-test corpus measures two-hop alone at TP=1, FP=0, FN=3 (precision 1.00, recall 0.25, F1 0.40). The two-hop hit is the existing depth-two scenario. Combining direct-call, one-hop, and two-hop signals yields TP=4, FP=0, FN=0 (P/R/F1 all 1.00) on this corpus. These results are fixture-specific and do not establish performance on real repositories.

Stage 17 historical totals remain asserted independently: module P/R=0.40/0.50, symbol=0.50/0.50, direct call=0.67/0.50, one-hop=1.00/0.25, and prior combined=0.75/0.75. Stage 19's combined metric adds two-hop and is not a replacement for that historical baseline.

## Failure, security, and component boundaries

Unresolved or ambiguous imports cannot form a path. Calls that are shadowed or outside the matching imported function's scope are skipped. The implementation consumes graph metadata only; it does not import or run repository modules. The API continues to require owned, registered revisions and persisted owner-scoped graphs. It caps each returned candidate list using the existing `limit` parameter and reports truncation as before.

The parser supplies call/import facts, the graph resolver supplies revision-scoped edges, ChangeGuard compares base and head evidence, persistence stores graph metadata, and the API serializes owner-scoped bounded results. No source bytes or new dependencies are introduced.

## Learning check and model answers

1. What does a two-hop candidate establish? **Answer:** A statically resolved test-to-function-to-function-to-changed-function path with source-line provenance; it does not establish execution or coverage.
2. Why keep two-hop separate from one-hop? **Answer:** Reviewers can see the additional path depth and evaluate its precision/recall independently.
3. What did this fixture show? **Answer:** Two-hop alone found one of four relevant tests with no false positives (P=1.00, R=0.25); adding it to the direct and one-hop union raised this synthetic corpus to P/R=1.00/1.00.
4. What should be tested before claiming broader quality? **Answer:** An independently reviewed corpus of real repository changes and test labels, plus cases for shadowing, aliases, unresolved imports, methods, and dynamic calls.
