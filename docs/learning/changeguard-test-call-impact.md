# Direct test-call impact candidates — Stage 15

## Concept and data flow

Stage 14 established that a test file imports a changed top-level symbol. Stage 15 adds a narrower syntactic check: the test file must contain a direct name call to the imported symbol inside a recognized test function. The parser records only the called name, line, and test-function scope; it never executes repository code or stores source text in the graph.

```text
AST test-function call sites
  + resolved import edge to changed module
  + imported symbol/alias matching a changed top-level name
  → direct static test-call candidate with base/head locations
```

The graph JSON now includes `test_calls` for these small parser facts. The decoder treats this field as optional so graph artifacts created before Stage 15 still load with no call evidence. The ChangeGuard API exposes a separate `test_call_candidate_count` and bounded `test_call_candidates` list, labeled `direct_static_test_call`.

## Labeled fixture

`tests/fixtures/changeguard_test_calls.json` adds an unused-import test to the Stage 13/14 scenario. Its five test files include: a test that calls the changed `charge` function, a test that imports `charge` but never calls it, a test importing a different symbol, a relevant test reaching `charge` through `src.billing`, and an unrelated identity test.

| Signal | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct module import | 1 | 2 | 1 | 0.33 | 0.50 | 0.40 |
| Direct changed-symbol import | 1 | 1 | 1 | 0.50 | 0.50 | 0.50 |
| Direct call in test function | 1 | 0 | 1 | 1.00 | 0.50 | 0.67 |

The direct-call signal removes the unused-import false positive in this fixture. It still misses the indirect billing path. These are measurements on five labeled files, not general performance results.

## Scope and limits

- Only simple `ast.Name` calls inside function scopes whose name begins with `test` are recorded. Attribute calls such as `client.charge()` are not resolved.
- The call name must match an imported changed top-level function or class, respecting an explicit import alias. A call to a same-named local or shadowed variable can still match; lexical binding analysis is not implemented.
- Calls in helpers, fixtures, setup methods, and indirect callees are not followed. This keeps the first signal small and deterministic.
- A syntactic call does not establish execution, assertion quality, test outcome, or runtime coverage.
- Graph artifacts retain test call names and line numbers, which are derived code metadata and remain owner-scoped. Source bytes are not stored.

## Verification and model answers

The parser test covers alias capture and exclusion of calls outside a test function. The ChangeGuard fixture compares all three candidate signals. The authenticated API test checks readback of call evidence from persisted graph artifacts. A persistence regression test confirms older graph JSON without `test_calls` decodes with an empty tuple. The complete suite passes: 75 tests and 9 subtests.

- The Stage 14 false positive occurs because import presence is not call presence; direct call evidence can filter that case.
- Recall stays at 0.50 because the billing test calls an intermediate service, not the changed payment function.
- Calls are kept as a separate evidence type instead of being combined with imports, so reviewers can see why a test was flagged.
- Aliases work by mapping the local call name back to the original imported name before matching changed symbols.
- Better behavioral evidence would require coverage or execution data, with provenance and its own labeled evaluation.
