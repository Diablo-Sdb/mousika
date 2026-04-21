# mousika

Mousika is a Python package for document compilation. The current codebase focuses on parsing Markdown into a structured document tree under `src/mousika/document_compilation/`.

## Setup

Install the development environment with:

```bash
uv sync
```

## Usage

Use the document compilation API directly from Python:

```python
from mousika.document_compilation import build_doc_tree

tree = build_doc_tree(doc_id="DOC-001", markdown="# Hello\n\nParagraph")
print(tree.root.children[0].content)
```

The package still exposes a `mousika` CLI entrypoint, but it currently only prints help text.

## Tests

Run the test suite with:

```bash
uv run python -m unittest discover tests
```

## Layout

```text
mousika/
|-- docs/
|-- src/mousika/document_compilation/
|-- tests/
|-- pyproject.toml
`-- README.md
```
