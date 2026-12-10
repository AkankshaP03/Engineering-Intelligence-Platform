# Changed-symbol test-impact candidates — Stage 14

## Concept

Stage 13 reported tests that directly import any changed module. That signal can overflag tests importing a different, unchanged symbol from the same file. The parser already records imported names, so Stage 14 adds a second, narrower candidate signal: a test module must have a resolved import edge to the changed module and explicitly import a changed top-level function or class.

```text
changed top-level symbols in base/head
  + resolved imports from recognized Python test modules
  + imported-name match against the changed symbol
  → symbol-level test-impact candidate with base/head import lines
```

The existing module-level candidate is retained for comparison. The API exposes `symbol_test_candidate_count` and a bounded `symbol_test_candidates` list with `direct_static_symbol_test_import` evidence scope.

## Fixture result

On `tests/fixtures/changeguard_test_impact.json`, the module-level rule predicts `test_checkout` and `test_receipt`. The symbol-level rule predicts only `test_checkout`, which explicitly imports the changed `charge` function. Against the two fixture labels (`test_checkout` and indirect `test_billing`):

| Signal | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct module import | 1 | 1 | 1 | 0.50 | 0.50 | 0.50 |
| Direct changed-symbol import | 1 | 0 | 1 | 1.00 | 0.50 | 0.67 |

These numbers describe a four-test fixture only. The precision gain comes with no recall gain because `test_billing` accesses the changed code through `src.billing` rather than importing the changed symbol directly.

## Evidence boundaries and trade-offs

- A matching import establishes that the test module imports a changed top-level name. It does not establish the test uses that name, executes, asserts the changed behavior, or would fail.
- Only resolved edges and exact imported names are considered. `import module`, star imports, transitive imports, and unresolved imports do not create a symbol-level candidate.
- Nested methods are excluded. A test importing a class is not treated as importing a changed method on that class.
- Base and head import locations are kept separate so removed and added imports remain attributable to a revision.
- Both candidate signals remain separate in the API and metrics. Combining them into one score would hide the evidence source and its distinct error profile.

Next evidence sources could include static call edges or runtime coverage, each labeled and evaluated independently against a larger set of human-reviewed test/PR pairs.

## Verification

The labeled evaluation test asserts both metric profiles. The ChangeGuard API integration test asserts the symbol name and evidence label. The full suite passes: 72 tests and 9 subtests. The focused ChangeGuard set passes: 7 tests.

## Model answers

- The symbol signal has higher precision on this fixture because it filters out the test importing only an unrelated symbol; this does not establish general precision.
- Its recall stays at 0.50 because the labeled billing test reaches the changed module indirectly.
- Keep module- and symbol-level signals distinct so a client can see whether a candidate came from module proximity or an explicit changed-name import.
- To establish actual exercised behavior, add call-path or coverage evidence and validate it on a broader, independently labeled dataset.
