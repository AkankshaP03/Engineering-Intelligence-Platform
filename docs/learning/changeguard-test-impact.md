# ChangeGuard Test-impact Candidates — Stage 13

## Concept

ChangeGuard can already identify resolved static imports into changed modules. Stage 13 reuses those edges to flag likely test files that directly import a changed module. It is a candidate rule for review, not proof that a test exercises a changed function.

```text
changed module paths
  + resolved imports from base and head graphs
  + common Python test-file path conventions
  → test-impact candidates with base/head import lines
```

Recognized test paths are Python files beneath a `test/` or `tests/` directory, names beginning `test_`, and names ending `_test.py`. Only resolved imports into changed module paths count. Candidates are grouped by test path and changed module, with import line evidence retained separately for base and head.

The ChangeGuard API returns `test_candidate_count` and a bounded `test_candidates` list. Each candidate labels its scope as `direct_static_test_import`. Candidate counts are not coverage scores and do not say that the test would fail after the change.

## Labeled baseline

`tests/fixtures/changeguard_test_impact.json` contains four test files and a hand-labeled set of two affected tests for a change to `src/payments.py`:

- `tests/test_checkout.py` directly imports the changed module and is labeled relevant.
- `tests/test_receipt.py` imports a different symbol from that same module and is labeled not affected by the changed `charge` behavior. The file-level rule flags it, producing a false positive.
- `tests/test_billing.py` exercises `src.billing`, which imports the changed payment module indirectly. It is labeled relevant, but the direct-import rule misses it, producing a false negative.
- `tests/test_identity.py` imports an unrelated module and is correctly not flagged.

On this fixture: TP=1, FP=1, FN=1; precision=0.50, recall=0.50, F1=0.50. This is a small smoke baseline designed to expose known failure modes, not a general performance claim.

## Implementation and trade-offs

`compare_graphs` filters base/head importer evidence using test path conventions, groups imports by `(test_path, changed_module_path)`, and retains source line numbers for both revisions. A small deterministic evaluator compares candidate paths against the fixture's hand-labeled relevant paths.

This is inexpensive and explainable because it reuses parser facts already available in the graph. It misses tests that reach changed code only through an intermediate module. It can overflag a test that imports an unchanged symbol from a changed file. More precise function-level test impact would require static call relationships or other test-to-symbol links, plus a larger labeled dataset and separate evaluation.

## Verification

One focused evaluation test builds both Git revisions from the labeled fixture and asserts candidate paths and P/R/F1. The API integration scenario also asserts the direct test candidate and its evidence label. The final full suite passes with 72 tests and 9 subtests.

## Model answers

**Why label these as candidates?** A module import proves only that the test file imports the changed module. It does not prove that the test invokes the changed symbol or verifies its behavior.

**Why include both false positive and false negative cases?** They reveal the rule's actual trade-offs: path/module-level evidence can overflag unrelated imports and misses transitive dependency paths.

**What does 0.50 precision mean here?** One of the two returned test paths is labeled relevant in this four-file fixture. It says nothing about other repositories.

**What would improve precision?** Resolve calls within test functions to changed symbols or use runtime coverage, then compare the signal with human-labeled PR/test pairs. Each source of evidence should remain labeled separately.

**Why not infer that candidate tests will fail?** Static imports cannot establish behavior, execution, assertion coverage, or expected outcomes.
