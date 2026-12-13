# ChangeGuard test-impact evaluation corpus — Stage 17

## Purpose

The previous five-test fixture showed that one intermediate function can recover a test missed by direct-call analysis. Stage 17 adds isolated repository scenarios to test alias handling, local-name shadowing, and a path that exceeds the one-intermediate-function limit. The corpus records expected candidate paths as well as relevant-test labels, so the test checks both per-case behavior and aggregate metrics.

## Cases

The corpus spans three synthetic repositories and nine test modules:

1. **Direct and one-hop paths (five tests):** direct imports/calls, an unused import, a test importing an unchanged symbol, and a test reaching changed code through one service function.
2. **Alias and shadowing (three tests):** an aliased imported call is relevant; a same-name local lambda shadows the imported function but still creates a static direct-call candidate.
3. **Two intermediate functions (one test):** the test calls `submit`, which calls `get_total`, which calls the changed `charge`; the one-intermediate rule misses it.

Each case creates a fresh temporary Git repository with base and head commits, parses both snapshots, and compares the candidate sets to checked-in expected paths. No repository code is executed.

## Aggregate results

Counts are micro-aggregated across all labeled test files: TP=2, FP=3, FN=2 for module imports; TP=2, FP=2, FN=2 for changed-symbol imports; TP=2, FP=1, FN=2 for direct calls; TP=1, FP=0, FN=3 for one-hop paths; and TP=3, FP=1, FN=1 for combined direct-call and one-hop candidates.

| Signal | Precision | Recall | F1 |
| --- | ---: | ---: | ---: |
| Module import | 0.40 | 0.50 | 0.44 |
| Changed-symbol import | 0.50 | 0.50 | 0.50 |
| Direct test call | 0.67 | 0.50 | 0.57 |
| One-intermediate path | 1.00 | 0.25 | 0.40 |
| Direct call + one-hop path | 0.75 | 0.75 | 0.75 |

These are measurements on nine synthetic test modules. The local-shadowing case is a false positive because the parser does not resolve assignment-based name binding. The depth-two case is a false negative because the resolver intentionally follows only one intermediate function. The corpus does not represent a sample of real repositories and should not be described as a general benchmark.

## Verification and next decision

The evaluation test asserts expected paths per repository before aggregating counts and metrics. The complete suite result is recorded in the Stage 17 row of `docs/roadmap.md`.

## Stage 18: local function binding filter

The shadowed-name false positive came from treating every matching call spelling as the imported function. The parser now collects conservative bindings within each named function scope: arguments, assignment targets, and nested declarations. It marks a call as shadowed when its spelling is bound locally. ChangeGuard skips those calls for direct test-call and path evidence, while retaining module and import evidence.

The nine-test corpus still yields module P=0.40/R=0.50 and changed-symbol import P=0.50/R=0.50. Direct-call results become TP=2, FP=0, FN=2 (P=1.00, R=0.50, F1=0.67); one-hop remains TP=1, FP=0, FN=3 (P=1.00, R=0.25, F1=0.40); combined direct-call and one-hop becomes TP=3, FP=0, FN=1 (P=1.00, R=0.75, F1=0.86). The evaluation also asserts the saved Stage 17 candidate sets and metrics, so the comparison is reproducible.

This is intentionally partial static binding analysis. It does not implement Python's full symbol table rules, closure resolution, dynamic attribute calls, or runtime execution. The improvement is limited to this synthetic fixture; the two-intermediate path remains missed.

Focused parser/evaluation checks: 9 passed and 8 subtests passed. Full suite: 77 passed and 17 subtests passed.

Before increasing path depth, grow the corpus with independently labeled repositories and test cases for aliases, shadowing, helper functions, class methods, and ambiguous imports. Compare recall gains with new false positives and analysis cost. Keep any future call-depth or runtime-coverage signal separate from current static evidence.


## Stage 19: two-intermediate paths

The test in the depth-two scenario calls `submit`, which calls `get_total`, which calls the changed `charge` function. Stage 19 reports this in a separate two-hop signal with both intermediate module/symbol identities and source-line evidence. The prior one-hop rule and the Stage 17 historical totals remain unchanged.

Across the same synthetic corpus, the two-hop signal yields TP=1, FP=0, FN=3 (P=1.00, R=0.25, F1=0.40). The union of direct-call, one-hop, and two-hop candidates yields TP=4, FP=0, FN=0 (P/R/F1=1.00/1.00/1.00). This set is small and synthetic; it does not establish general accuracy, runtime execution, or test coverage.

See `changeguard-two-hop-test-impact.md` for implementation boundaries and the learning check.


## Stages 20–27: API and documentation smoke set

A separate one-case fixture changes the handler for `GET /items`, leaves `GET /health` unchanged, and includes both a qualified `api.list_items` reference and an ambiguous short `list_items` mention. The API and documentation candidate sets each match one labeled item (P/R/F1=1.00/1.00/1.00). This is an end-to-end correctness check with negative controls, not a representative benchmark.

See `changeguard-api-documentation-impact.md` for evidence rules, failure cases, and the learning check.

## Stages 32–33: API and documentation signal fixture

The PR-shaped impact fixture uses five synthetic base/head repository pairs. It covers a modified route, an added route, a removed route, a dynamic route that must be skipped, and an unrelated change. Documentation labels cover qualified references, unique short names, ambiguous names, removed-symbol references, and plain prose. Each case asserts the exact candidate set before contributing to aggregate metrics.

The API-route and documentation-reference signals each measure TP=3, FP=0, FN=0 (P/R/F1=1.00) across these cases. The metric function is generalized to candidate identifiers while the existing test-impact evaluator remains compatible. The perfect aggregate reflects this compact, authored fixture only; independently reviewed repository changes are still needed for accuracy claims.

See `changeguard-pr-change-set.md` for the file manifest and revision-diff evaluation.
