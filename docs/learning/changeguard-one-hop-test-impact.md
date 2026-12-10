# One-intermediate-function test-impact candidates — Stage 16

## Concept and data flow

Stage 15 found direct calls from tests to changed functions, but missed tests that call an intermediate service. Stage 16 follows one additional static relationship:

```text
test function calls an imported service function
  → service function calls an imported changed function
  → candidate path with import and call lines at both steps
```

The parser records simple name calls that match imported names, including aliases, with their enclosing function scope. The graph persists these facts as metadata. ChangeGuard resolves only paths with one imported top-level function between the test and the changed top-level function. The API exposes a separate bounded `test_call_path_candidates` list and count, labeled `one_hop_static_test_call_path`.

## Evaluation

The five-test fixture labels checkout and billing tests as relevant. It includes two irrelevant direct imports (one of an unchanged symbol and one unused import) and an indirect billing path through `src.billing.create_invoice`.

| Signal | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct module import | 1 | 2 | 1 | 0.33 | 0.50 | 0.40 |
| Direct changed-symbol import | 1 | 1 | 1 | 0.50 | 0.50 | 0.50 |
| Direct test call | 1 | 0 | 1 | 1.00 | 0.50 | 0.67 |
| One-intermediate-function path | 1 | 0 | 1 | 1.00 | 0.50 | 0.67 |
| Direct-call plus one-hop paths | 2 | 0 | 0 | 1.00 | 1.00 | 1.00 |

These scores come from five test files and one changed function. The combined score only describes this fixture and is not a coverage or production-performance claim.

## Evidence and limits

- Each path retains the test import/call and intermediate import/call locations separately for base and head.
- Only simple name calls and explicitly resolved imports are followed. Module attributes such as `payments.charge()` are not resolved.
- The intermediate target must be a top-level function. Class methods, local shadowing, helper chains, multiple intermediate functions, and dynamic dispatch are out of scope.
- A parser call fact does not prove the test ran, the branch executed, or an assertion checked the intended behavior.
- `imported_calls` is derived metadata stored with each revision graph. Older graph payloads without it decode as empty. Source code is not persisted.

## Verification and model answers

Focused parser, persistence, API, and fixture tests cover call scope, aliases, old graph decoding, and returned path evidence. The complete suite passes: 75 tests and 9 subtests; the focused group passes 17 tests.

- The billing test was missed by direct-only evidence because it calls `create_invoice`; the service then calls `charge`.
- Preserving both call sites and imports makes the inferred relation inspectable instead of reporting an unsupported causal conclusion.
- One intermediate function is a deliberate bound; longer paths increase candidate recall but also require more resolution rules and can amplify false positives.
- The perfect combined score is an artifact of this tiny labeled fixture. Add more repositories and independently labeled changes before treating it as a quality result.
- Runtime coverage would provide execution evidence but must remain separately sourced and labeled.
