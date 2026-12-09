# Python AST Parsing: Stage 3

## What the parser adds

The ingestion snapshot gives us stable file bytes and paths. The parser turns Python syntax into structural facts that later modules can query: module names, class and function declarations, qualified names, imports, and source line ranges. It uses Python's standard-library `ast` module, so this milestone adds no runtime dependency.

Data flow:

```text
RepositorySnapshot
  → select .py and .pyi files
  → ast.parse each file's bytes
  → visit declarations and imports
  → sort facts deterministically
  → ParsedSnapshot(modules, diagnostics)
```

Each file is parsed independently. A syntax or decoding error becomes a `ParseDiagnostic` for that path; valid files still produce output. Diagnostics retain the error message and source location, not the source text.

## Important design choices

- A qualified name records lexical nesting, such as `Worker.run.local`.
- Decorator lines are included in a declaration's start range, so citations point to the declaration as a reader sees it.
- Async functions are represented as functions with `is_async=True`.
- Import records preserve aliases, relative import depth, source line, and enclosing function/class scope. This captures facts without claiming that an import proves runtime use.
- Module records and symbols contain paths and line ranges, not generated stable IDs. Stable cross-revision symbol identity needs an explicit revision-aware policy and belongs with graph modeling.
- The parser only reads in-memory snapshot bytes. It does not execute imports, evaluate decorators, or load modules.

## Alternatives and limits

Python's built-in AST is a small, clear first parser and understands Python syntax for the interpreter version in use. Tree-sitter offers multi-language parsing and often recovers from syntax errors, but adds dependencies and language grammar/version choices. It is a reasonable next option once multi-language support is an explicit requirement.

The current implementation parses `.py` and `.pyi` files only. It records class/function declarations and imports; it does not yet extract assignments, routes, calls, types, docstrings, or relationships between files. Line numbers are one-based. The results are not persisted or tied to an immutable Git revision, so they must not yet be treated as durable citations.

## Verification

Fixtures cover nested class/function scopes, decorators and line ranges, async functions, aliases and relative imports, imports inside functions, syntax-error isolation, empty package modules, non-Python filtering, and deterministic results. The current full suite passes with 28 tests and 9 subtests.

## Learning check with model answers

**Why use an AST instead of splitting source by blank lines or fixed line windows?** Syntax structure identifies declarations even when formatting changes, and AST nodes carry source locations. Text windows can split a function or join unrelated declarations.

**Why record an import as evidence without claiming a dependency edge yet?** An import statement is a parser fact. Whether it resolves in this repository, is used, or creates a meaningful runtime dependency requires additional resolution and policy. Keeping those steps separate preserves provenance.

**Why keep a syntax error local to its file?** One malformed file should not erase useful facts from all other files in the same snapshot. The diagnostic keeps the failure visible while valid modules still parse.

**Scenario: one fixture has invalid syntax and another has a valid function. What should the output contain?** The valid file's module and function facts, plus one diagnostic for the invalid file with its path and line. The parser should not return partial symbols from the invalid file.

**Scenario: a symbol moves lines in a later revision. Is its line number a stable ID?** No. A line range is a location in one snapshot. Cross-revision identity needs repository/revision context and a separate matching strategy.

**Implementation challenge: how do we prove decorator lines are included in a function's source range?** Build a fixture with a decorator on the line before `def`, parse it, and assert the symbol's `start_line` is the decorator line while its `end_line` reaches the function's final statement. The current tests cover this.
