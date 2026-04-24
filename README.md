# mousika

Mousika is a Python package for compiling human-written Markdown implementation documents into structured, traceable intermediate artifacts. The current codebase focuses on:

- parsing Markdown into a `DocTree`
- extracting a single-document `DocumentOutline`
- using an OpenAI Codex-backed LLM provider for outline normalization
- exposing the compilation steps through the `mousika` CLI

The larger system goal is described in [docs/top-level-design.md](docs/top-level-design.md): compile human solution documents and shared knowledge into auditable Scenario Pack drafts, then publish reviewed packs for controlled runtime generation.

## Setup

Install and sync the development environment:

```bash
uv sync
```

## Configuration

CLI configuration is loaded from `./mousika.toml`, `MOUSIKA_CONFIG`, or an explicit `--config` path. Common OpenAI Codex-related environment variables include:

- `OPENAI_CODEX_BIN`
- `OPENAI_CODEX_HOME`
- `OPENAI_CODEX_CWD`
- `OPENAI_CODEX_DEFAULT_MODEL`

Authenticate the local Codex environment when needed:

```bash
uv run mousika login
```

## CLI Usage

Run a simple LLM generation smoke test:

```bash
uv run mousika generate "hello"
```

Build a `DocTree` from a Markdown file:

```bash
uv run mousika build-doc-tree docs/samples/example.md
```

Extract a `DocumentOutline` from a Markdown file:

```bash
uv run mousika extract-outline docs/samples/example.md
```

Enable outline debug logs:

```bash
$env:MOUSIKA_DEBUG_OUTLINE='1'
uv run mousika extract-outline docs/samples/example.md
```

## Python API

Use the document compilation API directly from Python:

```python
from mousika.document_compilation import build_doc_tree

tree = build_doc_tree(
    doc_id="DOC-001",
    doc_name="example.md",
    markdown="# Hello\n\nParagraph",
)
print(tree.root.children[0].content)
```

Outline extraction requires an `OutlineNormalizer`, normally backed by `LLMClient`:

```python
from mousika.document_compilation import (
    LLMOutlineNormalizer,
    build_doc_tree,
    build_document_outline,
)
from mousika.llm import LLMClient

doc_tree = build_doc_tree(
    doc_id="DOC-001",
    doc_name="example.md",
    markdown="## Preparation\nConfirm target host.\n",
)
client = LLMClient.from_env()
normalizer = LLMOutlineNormalizer(client=client)
outline = build_document_outline(doc_tree, normalizer=normalizer)
```

## Tests

Run the full test suite:

```bash
uv run python -m unittest discover tests
```

Run focused tests during iteration:

```bash
uv run python -m unittest tests.test_doc_tree tests.test_outline_extraction
uv run python -m unittest tests.llm.test_prompts
```

## Project Layout

```text
mousika/
|-- docs/
|   |-- top-level-design.md
|   |-- document-compilation.md
|   `-- outline-extraction-design.md
|-- src/mousika/
|   |-- cli.py
|   |-- config.py
|   |-- document_compilation/
|   `-- llm/
|-- tests/
|-- pyproject.toml
`-- README.md
```
