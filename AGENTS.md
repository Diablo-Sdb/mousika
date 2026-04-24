
# Behavioral guidelines

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.


# Repository Guidelines

## Project Structure & Module Organization
Source code lives under `src/mousika/`. Use `src/mousika/cli.py` for the command-line entrypoint, `src/mousika/document_compilation/` for markdown-to-tree compilation, and `src/mousika/llm/` for client, auth, config, and generation flows. Tests live in `tests/`, with LLM-focused coverage in `tests/llm/`. Design notes and domain docs belong in `docs/`.

## Build, Test, and Development Commands
Install and sync the environment with `uv sync`. Run CLI smoke tests with `uv run mousika generate "hello"` or `uv run mousika login`. Build document artifacts with `uv run mousika build-doc-tree <markdown_path>` and `uv run mousika extract-outline <markdown_path>`. Execute the full test suite with `uv run python -m unittest discover tests`. Run a focused module during iteration, for example `uv run python -m unittest tests.test_cli`.

## Coding Style & Naming Conventions
Target Python `>=3.11` and keep imports, typing, and control flow consistent with the existing codebase. Use 4-space indentation, `snake_case` for functions and modules, `PascalCase` for classes, and `UPPER_SNAKE_CASE` for constants. Keep modules narrowly scoped. Prefer explicit type hints on public APIs and new test doubles. No formatter or linter is configured in `pyproject.toml`, so match the surrounding style and keep changes minimal.

## Testing Guidelines
Tests use the standard library `unittest` package. Add new tests beside the affected area: document tree behavior in `tests/test_doc_tree.py`, LLM and CLI behavior in `tests/llm/`. Name files `test_*.py` and test methods `test_*`. Cover both success paths and failure handling, especially around config resolution, authentication, and CLI output.

## Commit & Pull Request Guidelines
Git history is not available in this workspace snapshot, so no repository-specific commit pattern can be verified. Use short, imperative commit subjects such as `Add Codex CLI path override test`. Keep pull requests focused, explain user-visible behavior changes, list test commands run, and link related issues or design docs. Include terminal output or screenshots only when CLI behavior or documentation rendering changes.

## Configuration & Security Tips
Prefer CLI configuration through `load_cli_config()` and provider construction through `LLMClient.from_env()` or `LLMClient.from_provider_config(...)`. Common variables include `OPENAI_CODEX_BIN`, `OPENAI_CODEX_HOME`, `OPENAI_CODEX_CWD`, and `OPENAI_CODEX_DEFAULT_MODEL`. Do not commit credentials, local Codex state, or ad hoc log files unless they are intentionally part of a reproducible test fixture.
