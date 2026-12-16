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
  tests/fixtures/real_prs.json --json-out docs/evaluation/real-prs-reexport.json
```

## Results

| | Baseline | + package exports, broad cap |
|---|---:|---:|
| Micro recall (hits / edited tests) | 0.30 (14/47) | **0.40** (19/47) |
| Micro precision (hits / predicted) | 0.50 | **0.38** |
| Macro recall (mean per PR) | 0.42 | **0.59** |
| PRs with at least one correct test | 13/29 | **18/29** |
| PRs with no specific prediction | 11/30 | 7/30 |
| PRs with a broad-impact case | — | 5/30 |
| Time per PR (fetch cached) | ~1 s | ~1 s |

| Repository | Baseline recall | Final recall | Final precision |
|---|---:|---:|---:|
| `psf/requests` | 9/9 | 9/9 | 9/11 |
| `pallets/flask` | 5/23 | 5/23 | 5/22 |
| `encode/httpx` | 0/15 | 5/15 | 5/17 |

Per-PR results: `real-prs-baseline.json` and `real-prs-reexport.json`.

## What the baseline showed

`requests` tests import the module they test (`from requests.models import ...`), and ChangeGuard found every edited test. `httpx` and `flask` tests import the package (`import httpx`, then `httpx.URL(...)`), which re-exports names from private modules (`httpx/_urls.py`). ChangeGuard followed direct imports only, so `httpx` scored zero.

## Change 1: follow package exports

The parser now records `name.attribute` reads in test modules when `name` is an import binding. Impact analysis resolves `from pkg import X` and `pkg.X` through module-level re-exports (`from ._impl import X`, aliases, and `*`) to the declaring module, up to four hops, with cycle protection. Evidence appears as a new signal, `reexport_test_candidates`, labeled "test uses changed declaration via package export".

Uncapped, this raised micro recall to 0.62 and lowered precision to 0.17. Five Flask PRs changed one method of `Flask`; the class's fingerprint changes, and about 27 test files use `flask.Flask`, so each of those PRs predicted about 27 tests.

## Change 2: broad-impact cap

A changed declaration that package exports connect to more than 10 test files becomes one review case, **"Run the full test suite: `Flask` is reachable from N test files"**, instead of N per-file cases. Direct-call, call-path, and import signals still produce per-file cases. Broad cases do not count as predictions in scoring.

In all five broad PRs, the edited tests were inside the uncapped reach set (2/2, 4/5, 2/2, 1/1, 4/4), so "run the full suite" was correct advice. Recall drops on those PRs because a suite-level recommendation is not a file-level prediction.

## Remaining misses

7 PRs still produce no specific prediction. Known causes:

- **Inheritance.** `flask#6133` changes `Scaffold`; tests use `Flask`, which inherits from it through `App`. Base classes are not followed.
- **Class-level granularity.** A change to one method marks the whole class as changed, which drives the broad cases above.
- The other misses (`flask#5917`, `flask#5736`, `httpx#3412`, `httpx#3367`, `httpx#3187`) have not been individually diagnosed yet.

## Limits of this evaluation

- 30 PRs from three well-structured libraries; results will differ on applications and monorepos.
- Ground truth is "tests the author edited", not "tests that should run". It undercounts relevant tests and so understates precision.
- The held-out snapshot is synthetic (source from head, tests from base). It is analysis-only and never persisted.
