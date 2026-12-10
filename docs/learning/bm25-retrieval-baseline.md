# BM25 Retrieval Baseline: Stage 6

## What this stage builds

The lexical retrieval baseline builds an in-memory BM25 index over a Git-bound repository snapshot. It returns source chunks with the repository ID, commit SHA, relative file path, and one-based line range. It does not send source to a provider or persist the index.

```text
verified repository snapshot
  → decode allowlisted text files
  → split into 80-line windows with 15-line overlap
  → tokenize words and full/split code identifiers
  → compute BM25 scores for a query
  → return ranked chunks with path and line citations
```

## BM25 in plain terms

BM25 combines three signals. A query term appearing more often in a chunk tends to raise its score. A term appearing in nearly every chunk is less informative than a rare term. A length adjustment prevents long chunks from winning just because they contain more words. The implementation uses `k1=1.5` and `b=0.75`; these are baseline parameters, not tuned values.

The tokenizer keeps the complete identifier and adds components split on underscores and camel-case boundaries. For example, `RepositorySnapshot` can match as a whole or through `repository` and `snapshot`. This helps code queries while retaining ordinary word search.

## Evidence and safety boundary

- The index refuses a snapshot without repository and commit identity.
- Chunk line ranges are one-based and point to the exact text returned in each hit.
- Indexing stays in memory and uses the ingestion snapshot's existing file/byte bounds.
- The decoder honors Python source encoding declarations for `.py` and `.pyi`; undecodable files are skipped with a path-only diagnostic.
- Snapshot filename exclusions are not secret detection. No source is sent to an external service by this stage.
- Ranking is lexical; it does not understand semantic similarity, resolve intent, or generate answers.

## Evaluation dataset and measured fixture result

The compact, versioned dataset and its corpus fixtures live in `tests/fixtures/retrieval_baseline/`. Three queries label expected source paths for commit validation, safe ingestion, and repository authorization. Evaluation collapses multiple chunks from one file to that file's best rank, then macro-averages binary Precision@K, Recall@K, Hit@K, MRR@K, and nDCG@K. Mean latency is reported as an observation but is not a stable test assertion.

Observed on the synthetic fixture at K=3: Precision@3 **0.444**, Recall@3 **1.000**, Hit@3 **1.000**, MRR@3 **1.000**, and nDCG@3 **1.000**. These are correctness smoke results on three queries, not general performance claims. The full suite has 45 passing tests and 9 passing subtests.

## Limitations and next experiments

- Fixed line windows are a simple baseline and can split a symbol. Compare against AST-aware symbol chunks using the same labeled queries.
- The dataset is intentionally tiny; build a broader labeled corpus before making retrieval quality claims.
- BM25 is the first comparator. Add dense-only, hybrid, RRF, and reranking only as separate measured experiments.
- Search currently ranks one revision at a time and has no API, persistence, cache, or authorization layer.

## Learning check with model answers

**Why does BM25 use inverse document frequency?** A common term contributes little evidence because it appears in many documents; a rare term can help distinguish relevant code.

**Why require the snapshot's repository and commit identity?** A ranked source citation is useful only when it identifies the code version it came from. Binding at index construction prevents anonymous or mixed-revision evidence.

**What does Recall@K = 1.0 mean on this fixture?** Every labeled relevant path appeared in the top three unique file results for each of the three queries. It says nothing about an unrelated repository or a larger query set.

**Why can Precision@3 be 0.444 while MRR@3 and nDCG@3 are 1.0?** Every query's first relevant result ranked first, and all labeled relevant paths were found; the top three also contain unrelated files, reducing precision.

**Scenario: a query matches no indexed term. What should search return?** An empty result tuple, rather than arbitrary zero-score documents.

**Implementation challenge: how would you compare fixed windows with AST chunks fairly?** Keep this query set and relevance labels fixed, build each index from the same commits, run the same K values, report the same ranking metrics and latency methodology, and avoid tuning on the test queries.
