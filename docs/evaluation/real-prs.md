# ChangeGuard on 30 real pull requests

**Question.** Before the author wrote or edited any tests, would ChangeGuard have pointed a reviewer at the test files the author ended up changing?

## Corpus

30 merged pull requests, 10 each from `psf/requests`, `pallets/flask`, and `encode/httpx` (`tests/fixtures/real_prs.json`, SHAs pinned). Selection rule: the PR changes at least one non-test Python file and at least one test file. Excluded: typo, formatting, CI, Python-version, and annotation-sweep PRs, and refactors touching 19+ files. Selection was by those rules only, before any results were seen.

## Method

For each PR (`src/engineering_intelligence/evaluation/real_prs.py`):

1. Fetch the merge base and PR head read-only into the bare Git cache.
2. **Hold out the PR's test edits.** Build an analysis-only head snapshot in which every test file has its merge-base content and tests added by the PR are absent. Only source changes remain, so a test cannot be predicted because the author edited it.
3. Run ChangeGuard (merge base vs held-out head) and take the test files named by `test` review cases.
4. **Ground truth:** test files that existed at the merge base and that the PR modified or deleted. Tests the PR added cannot be named in advance; they are counted but not scored.

Precision is *edit precision*: a predicted test the author did not edit may still be the right one to run, so it is a lower bound on usefulness. One PR (`requests#6644`) only added a test and is not scorable.

Reproduce:

```sh
PYTHONPATH=src .venv/bin/python -m engineering_intelligence.evaluation.real_prs \
  tests/fixtures/real_prs.json --json-out docs/evaluation/real-prs-methods.json
```

## Results

| | Baseline | + package exports, broad cap | + class hierarchy, method use |
|---|---:|---:|---:|
| Micro recall (hits / edited tests) | 0.30 (14/47) | 0.40 (19/47) | **0.53** (25/47) |
| Micro precision (hits / predicted) | 0.50 | 0.38 | **0.41** |
| Macro recall (mean per PR) | 0.42 | 0.59 | **0.67** |
| PRs with at least one correct test | 13/29 | 18/29 | **21/29** |
| PRs with no specific prediction | 11/30 | 7/30 | 5/30 |
| PRs with a broad-impact case | — | 5/30 | 5/30 |
| Time per PR (fetch cached) | ~1 s | ~1 s | ~1 s |

| Repository | Baseline recall | Final recall | Final precision |
|---|---:|---:|---:|
| `psf/requests` | 9/9 | 9/9 | 9/11 |
| `pallets/flask` | 5/23 | 11/23 | 11/33 |
| `encode/httpx` | 0/15 | 5/15 | 5/17 |

The README chart is generated from these files by `scripts/render_evaluation_chart.py`. Per-PR results: `real-prs-baseline.json`, `real-prs-reexport.json`, and `real-prs-methods.json`. No PR lost recall at any step.

## What the baseline showed

`requests` tests import the module they test (`from requests.models import ...`), and ChangeGuard found every edited test. `httpx` and `flask` tests import the package (`import httpx`, then `httpx.URL(...)`), which re-exports names from private modules (`httpx/_urls.py`). ChangeGuard followed direct imports only, so `httpx` scored zero.

## Change 1: follow package exports

The parser now records `name.attribute` reads in test modules when `name` is an import binding. Impact analysis resolves `from pkg import X` and `pkg.X` through module-level re-exports (`from ._impl import X`, aliases, and `*`) to the declaring module, up to four hops, with cycle protection. Evidence appears as a new signal, `reexport_test_candidates`, labeled "test uses changed declaration via package export".

Uncapped, this raised micro recall to 0.62 and lowered precision to 0.17. Five Flask PRs changed one method of `Flask`; the class's fingerprint changes, and about 27 test files use `flask.Flask`, so each of those PRs predicted about 27 tests.

## Change 2: broad-impact cap

A changed declaration that package exports connect to more than 10 test files becomes one review case, **"Run the full test suite: `Flask` is reachable from N test files"**, instead of N per-file cases. Direct-call, call-path, and import signals still produce per-file cases. Broad cases do not count as predictions in scoring.

In all five broad PRs, the edited tests were inside the uncapped reach set (2/2, 4/5, 2/2, 1/1, 4/4), so "run the full suite" was correct advice. Recall drops on those PRs because a suite-level recommendation is not a file-level prediction.

## Diagnosing the remaining misses

After change 2, seven PRs had no specific prediction. Each was diagnosed by comparing the changed declarations with the author's test edits:

| Cause | PRs | Pattern |
|---|---|---|
| Method called on a fixture | `flask#5917`, `flask#5736` | Changed `App.add_url_rule` and `Blueprint.app_template_filter`; tests call `app.add_url_rule(...)` on a pytest fixture and never import the changed name |
| Inheritance | `flask#6133`, and the two above | Changed classes are `sansio` bases (`Scaffold` → `App` → `Flask`); tests touch only the public subclasses |
| Private helper behind a public class | `httpx#3412`, `#3367`, `#3187` | Changed `ZStandardDecoder`, `encode_json`, `percent_encoded`; tests construct `httpx.Response`, `httpx.Request`, `httpx.URL`, which call them internally |
| Statically invisible | `flask#6133` | The new method is reached only as `getattr(client, "query")` from a parametrize string |

## Change 3: class hierarchy and method use

- The parser records base-class expressions for each class (`Base`, `module.Base`) and, in test modules, every attribute name read on any object (`client.options`, `app.add_url_rule`).
- Base classes are resolved through imports, aliases, `from pkg import submodule`, and re-exports, then closed transitively (depth 8, cycle-safe).
- New signal, `method_test_candidates`: a changed method `C.m` links to a test that reaches `C` or a subclass of `C` (by import or package export) **and** reads `.m`. Receivers are untyped, so both conditions are required. Dunder methods are excluded; they are called implicitly and stay class-level evidence.
- The broad cap applies to method use too, so common names (`get`, `route`) across many tests collapse to one suite-level case.

Result: `flask#5917` 0 → 3/4, `flask#5736` 0 → 2/2, `flask#5818` 0 → 1/2. Precision rose slightly because the new predictions are mostly correct.

## Remaining misses

5 PRs still produce no specific prediction:

- **Private helpers behind hub classes** (`httpx#3412`, `#3367`, `#3187`). Linking a helper to the public class that calls it is feasible, but `Response`, `Request`, and `URL` are used by most test files, so these would become broad cases rather than file-level hits. Deferred.
- **Dynamic access** (`flask#6133`): `getattr` with a string. Out of scope for static analysis.
- **Hub classes** (`flask#5637`): the edited test is inside the broad set; the suite-level case is correct but scores no hit.

## Limits of this evaluation

- 30 PRs from three well-structured libraries; results will differ on applications and monorepos.
- Ground truth is "tests the author edited", not "tests that should run". It undercounts relevant tests and so understates precision.
- The held-out snapshot is synthetic (source from head, tests from base). It is analysis-only and never persisted.
