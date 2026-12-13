# Stages 20–27: API and documentation impact

## Concept and data flow

This slice extends ChangeGuard's existing revision-bound graph comparison with two evidence types:

1. The parser records route-shaped Python decorators only when the route path and HTTP methods are literal values. It associates each route method/path and decorator line with the decorated function's qualified name.
2. The parser scans Markdown and reStructuredText inline code spans and records only identifier-shaped mentions with path and line. It retains no document body.
3. The graph builder carries these facts with the same repository, commit, and snapshot identity as existing code metadata. JSON persistence includes new fields; older artifacts without these fields still load as empty facts.
4. The comparator finds routes whose handler symbols changed. It also finds documentation mentions that exactly name a changed qualified symbol, or use a short name that is unique across the graph pair.
5. The authenticated ChangeGuard response includes independent API and documentation candidate lists, total counts, evidence labels, and the existing per-list limit/truncation behavior.

The implementation adds no dependency, database migration, source-text persistence, or code execution.

## Why this approach

A useful impact report should show which declared API entry points and docs refer to changed code. Reusing AST and graph facts keeps those results revision-specific and reviewable. Searching all prose for names would find more mentions but create weaker, ambiguous links. This implementation therefore recognizes only literal route decorators and explicit code-span documentation references.

Other choices, such as importing the application to inspect its runtime router or using framework plugins, could discover dynamic registrations and prefixes. They would execute code or add framework/version coupling. Those approaches are deferred. `include_router` prefixes, dynamic paths/methods, custom registration helpers, docstrings, plain-text mentions, and dynamic documentation generators remain outside the current evidence model.

## Behavior and limits

Recognized decorator attributes include common `get`, `post`, `put`, `patch`, `delete`, `options`, `head`, `route`, and `api_route` forms. A syntactically matching decorator is a route-shaped static fact; the parser does not prove that FastAPI or Starlette registered it at runtime. For `route`/`api_route`, method lists must be literal strings. Dynamic expressions are skipped. The method/path/handler and their source lines remain visible in the result.

Documentation matches are limited to inline code spans containing an identifier or qualified identifier. Fully qualified references match exactly. Short references match only when the symbol name is unique across the compared graphs. Ambiguous and unmatched references are ignored. Invalid UTF-8 documentation creates a parse diagnostic.

Each response list follows the existing 1–200 limit. The response carries total counts and sets `truncated` when any evidence list exceeds the requested limit. The analysis still loads both graph JSON artifacts and computes full candidate sets before clipping; response limits do not cap comparison CPU or memory.

These are static candidates. They do not prove that a route is reachable, that a client calls it, that a document is read, or that a test executes. The fixture contains one relevant route and one relevant documentation file, so its perfect metrics are only a correctness smoke check.

## Evaluation

The labeled fixture changes a handler behind `GET /items`, leaves `GET /health` unchanged, and documents the changed handler with a qualified code-span reference. It also includes a duplicate symbol name in another module and an ambiguous short documentation mention. The route and documentation signals each predict the single labeled relevant item: TP=1, FP=0, FN=0 (P=1.00, R=1.00). The fixture is intentionally small; independent real repository and pull request labels are still needed for quality claims.

## Stage map

- **20:** Extract literal route decorators and handler identities.
- **21:** Map changed handler symbols to base/head route evidence.
- **22:** Measure API candidates on a labeled smoke fixture.
- **23:** Extract explicit Markdown/RST code-span references and report decode errors.
- **24:** Match qualified or globally unique references to changed symbols.
- **25:** Measure documentation candidates and ambiguity handling.
- **26:** Expose both signals through the existing owner-scoped, bounded API.
- **27:** Preserve old graph compatibility, update project guidance, and verify the full suite.

## Learning check and model answers

1. What does an API candidate show? **Answer:** A changed handler symbol and one or more literal route decorators from the compared revision graphs; it does not prove runtime registration or reachability.
2. Why only explicit documentation code spans? **Answer:** They provide stronger, line-addressable references than ordinary prose matches, which are often ambiguous.
3. When may an unqualified symbol reference match? **Answer:** Only when that name identifies one symbol across the base/head graph pair.
4. What happens to old graph rows? **Answer:** Missing route/reference fields decode as empty tuples, so existing persisted rows remain readable.
5. What does P/R=1.00/1.00 mean here? **Answer:** The one labeled smoke fixture was predicted correctly; it is not a general accuracy estimate.
6. What should improve next? **Answer:** Add independently reviewed repositories and PRs, including dynamic route registration, router prefixes, duplicate names, and docs that use ordinary prose or generated API descriptions.
