# Repository Guidelines

## Project Structure & Module Organization
Source code lives under `src/mousika/`. Use `src/mousika/cli.py` for the command-line entrypoint, `src/mousika/document_compilation/` for markdown-to-tree compilation, and `src/mousika/llm/` for client, auth, config, and generation flows. Tests live in `tests/`, with LLM-focused coverage in `tests/llm/`. Design notes and domain docs belong in `docs/`.

## Build, Test, and Development Commands
Install and sync the environment with `uv sync`. Run the CLI locally with `uv run mousika generate "hello"` or `uv run mousika login --device-auth`. Execute the full test suite with `uv run python -m unittest discover tests`. Run a focused module during iteration, for example `uv run python -m unittest tests.llm.test_cli`.

## Coding Style & Naming Conventions
Target Python `>=3.11` and keep imports, typing, and control flow consistent with the existing codebase. Use 4-space indentation, `snake_case` for functions and modules, `PascalCase` for classes, and `UPPER_SNAKE_CASE` for constants. Keep modules narrowly scoped. Prefer explicit type hints on public APIs and new test doubles. No formatter or linter is configured in `pyproject.toml`, so match the surrounding style and keep changes minimal.

## Testing Guidelines
Tests use the standard library `unittest` package. Add new tests beside the affected area: document tree behavior in `tests/test_doc_tree.py`, LLM and CLI behavior in `tests/llm/`. Name files `test_*.py` and test methods `test_*`. Cover both success paths and failure handling, especially around config resolution, authentication, and CLI output.

## Commit & Pull Request Guidelines
Git history is not available in this workspace snapshot, so no repository-specific commit pattern can be verified. Use short, imperative commit subjects such as `Add Codex CLI path override test`. Keep pull requests focused, explain user-visible behavior changes, list test commands run, and link related issues or design docs. Include terminal output or screenshots only when CLI behavior or documentation rendering changes.

## Configuration & Security Tips
Prefer environment-based configuration through `LLMSettings.from_env()`. Common variables include `OPENAI_CODEX_BIN`, `OPENAI_CODEX_HOME`, `OPENAI_CODEX_CWD`, and `OPENAI_CODEX_DEFAULT_MODEL`. Do not commit credentials, local Codex state, or ad hoc log files unless they are intentionally part of a reproducible test fixture.
