from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import uuid4

from markdown_it import MarkdownIt
from markdown_it.token import Token

EXCLUDED_SECTION_TITLES = ("系统环境配置",)


class NodeType(StrEnum):
    DOCUMENT = "document"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    BULLET_LIST = "bullet_list"
    ORDERED_LIST = "ordered_list"
    LIST_ITEM = "list_item"
    CODE_BLOCK = "code_block"
    TABLE = "table"
    QUOTE = "quote"


class ContentType(StrEnum):
    CONTAINER = "container"
    TEXT = "text"
    SHEET = "sheet"
    CODE = "code"


@dataclass(slots=True)
class DocNode:
    node_id: str
    node_type: NodeType
    content_type: ContentType = ContentType.CONTAINER
    content: str | None = None
    level: int | None = None
    attrs: dict[str, Any] = field(default_factory=dict)
    children: list["DocNode"] = field(default_factory=list)


@dataclass(slots=True)
class DocTree:
    doc_id: str
    doc_name: str
    doc_path: str | None
    summary: str | None
    root: DocNode


_markdown_parser = MarkdownIt("commonmark").enable("table")


def parse_markdown_tokens(markdown: str) -> list[Token]:
    return _markdown_parser.parse(markdown)


def _new_node_id() -> str:
    return str(uuid4())


def _extract_inline_text(token: Token) -> str:
    if token.content:
        return token.content.strip()

    if not token.children:
        return ""

    parts: list[str] = []
    for child in token.children:
        if child.content:
            parts.append(child.content)
    return "".join(parts).strip()


def _build_inline_container_node(parent: DocNode, token: Token, node_type: NodeType) -> DocNode:
    level = None
    if node_type is NodeType.HEADING and token.tag.startswith("h"):
        try:
            level = int(token.tag[1:])
        except ValueError:
            level = None

    return DocNode(
        node_id=_new_node_id(),
        node_type=node_type,
        content_type=ContentType.TEXT,
        content=_extract_inline_text(token),
        level=level,
    )


def _build_code_block_node(parent: DocNode, token: Token) -> DocNode:
    attrs: dict[str, Any] = {}
    if token.info:
        attrs["lang"] = token.info.strip().split()[0]

    return DocNode(
        node_id=_new_node_id(),
        node_type=NodeType.CODE_BLOCK,
        content_type=ContentType.CODE,
        content=token.content,
        attrs=attrs,
    )


def _container_node_for_token(parent: DocNode, token: Token) -> DocNode:
    if token.type == "bullet_list_open":
        return DocNode(
            node_id=_new_node_id(),
            node_type=NodeType.BULLET_LIST,
            attrs={"ordered": False},
        )

    if token.type == "ordered_list_open":
        attrs: dict[str, Any] = {"ordered": True}
        if token.attrs and "start" in token.attrs:
            attrs["start"] = token.attrs["start"]
        return DocNode(
            node_id=_new_node_id(),
            node_type=NodeType.ORDERED_LIST,
            attrs=attrs,
        )

    if token.type == "list_item_open":
        return DocNode(
            node_id=_new_node_id(),
            node_type=NodeType.LIST_ITEM,
        )

    return DocNode(
        node_id=_new_node_id(),
        node_type=NodeType.QUOTE,
    )


def _extract_table_cell_text(tokens: list[Token], start_index: int) -> tuple[str, int]:
    parts: list[str] = []
    index = start_index

    while index < len(tokens):
        token = tokens[index]
        if token.type in {"th_close", "td_close"}:
            break
        if token.type == "inline":
            text = _extract_inline_text(token)
            if text:
                parts.append(text)
        index += 1

    return " ".join(parts).strip(), index


def _build_table_node(parent: DocNode, tokens: list[Token], start_index: int) -> tuple[DocNode, int]:
    headers: list[str] = []
    rows: list[list[str]] = []
    aligns: list[str | None] = []
    current_row: list[str] = []
    in_header = False
    index = start_index + 1

    while index < len(tokens):
        token = tokens[index]

        if token.type == "table_close":
            break

        if token.type == "thead_open":
            in_header = True
            index += 1
            continue

        if token.type == "thead_close":
            in_header = False
            index += 1
            continue

        if token.type == "tr_open":
            current_row = []
            index += 1
            continue

        if token.type == "tr_close":
            if in_header:
                headers = current_row
            elif current_row:
                rows.append(current_row)
            current_row = []
            index += 1
            continue

        if token.type in {"th_open", "td_open"}:
            if token.attrs and "style" in token.attrs:
                style = token.attrs["style"]
                align = None
                if "text-align:left" in style:
                    align = "left"
                elif "text-align:center" in style:
                    align = "center"
                elif "text-align:right" in style:
                    align = "right"
                if token.type == "th_open":
                    aligns.append(align)
            elif token.type == "th_open":
                aligns.append(None)

            cell_text, index = _extract_table_cell_text(tokens, index + 1)
            current_row.append(cell_text)
            index += 1
            continue

        index += 1

    table_node = DocNode(
        node_id=_new_node_id(),
        node_type=NodeType.TABLE,
        content_type=ContentType.SHEET,
        attrs={
            "headers": headers,
            "rows": rows,
            "aligns": aligns,
        },
    )
    return table_node, index


def _filter_excluded_sections(nodes: list[DocNode]) -> list[DocNode]:
    filtered: list[DocNode] = []
    skip_level: int | None = None

    for node in nodes:
        if node.node_type is NodeType.HEADING and node.level is not None:
            heading_text = (node.content or "").strip()
            if any(heading_text == title or heading_text.startswith(f"{title}（") for title in EXCLUDED_SECTION_TITLES):
                skip_level = node.level
                continue
            if skip_level is not None and node.level <= skip_level:
                skip_level = None

        if skip_level is not None:
            continue
        filtered.append(node)

    return filtered


def build_doc_tree(
    *,
    doc_id: str,
    doc_name: str,
    markdown: str,
    doc_path: str | None = None,
    summary: str | None = None,
) -> DocTree:
    root = DocNode(
        node_id=_new_node_id(),
        node_type=NodeType.DOCUMENT,
        content_type=ContentType.CONTAINER,
    )
    tokens = parse_markdown_tokens(markdown)
    stack: list[DocNode] = [root]

    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.type in {"heading_open", "paragraph_open", "inline", "heading_close", "paragraph_close"}:
            if token.type == "inline":
                parent = stack[-1]
                if parent.node_type is NodeType.DOCUMENT:
                    paragraph_node = _build_inline_container_node(parent, token, NodeType.PARAGRAPH)
                    parent.children.append(paragraph_node)
                elif parent.node_type is NodeType.QUOTE:
                    paragraph_node = _build_inline_container_node(parent, token, NodeType.PARAGRAPH)
                    parent.children.append(paragraph_node)
                elif parent.node_type is NodeType.LIST_ITEM:
                    paragraph_node = _build_inline_container_node(parent, token, NodeType.PARAGRAPH)
                    parent.children.append(paragraph_node)
                elif parent.node_type in {NodeType.BULLET_LIST, NodeType.ORDERED_LIST}:
                    paragraph_node = _build_inline_container_node(parent, token, NodeType.PARAGRAPH)
                    parent.children.append(paragraph_node)
                elif parent.node_type in {NodeType.PARAGRAPH, NodeType.HEADING}:
                    parent.content = _extract_inline_text(token)
                index += 1
                continue

            if token.type == "heading_open":
                parent = stack[-1]
                heading_node = DocNode(
                    node_id=_new_node_id(),
                    node_type=NodeType.HEADING,
                    content_type=ContentType.TEXT,
                    level=int(token.tag[1:]) if token.tag.startswith("h") else None,
                )
                parent.children.append(heading_node)
                stack.append(heading_node)
                index += 1
                continue

            if token.type == "paragraph_open":
                parent = stack[-1]
                paragraph_node = DocNode(
                    node_id=_new_node_id(),
                    node_type=NodeType.PARAGRAPH,
                    content_type=ContentType.TEXT,
                )
                parent.children.append(paragraph_node)
                stack.append(paragraph_node)
                index += 1
                continue

            if token.type in {"heading_close", "paragraph_close"}:
                if len(stack) > 1:
                    stack.pop()
                index += 1
                continue

        if token.type in {"bullet_list_open", "ordered_list_open", "list_item_open", "blockquote_open"}:
            parent = stack[-1]
            container_node = _container_node_for_token(parent, token)
            stack[-1].children.append(container_node)
            stack.append(container_node)
            index += 1
            continue

        if token.type in {"bullet_list_close", "ordered_list_close", "list_item_close", "blockquote_close"}:
            if len(stack) > 1:
                stack.pop()
            index += 1
            continue

        if token.type == "table_open":
            parent = stack[-1]
            table_node, table_close_index = _build_table_node(parent, tokens, start_index=index)
            stack[-1].children.append(table_node)
            index = table_close_index + 1
            continue

        if token.type in {"fence", "code_block"}:
            parent = stack[-1]
            stack[-1].children.append(_build_code_block_node(parent, token))
            index += 1
            continue

        index += 1

    return DocTree(
        doc_id=doc_id,
        doc_name=doc_name,
        doc_path=doc_path,
        summary=summary,
        root=DocNode(
            node_id=root.node_id,
            node_type=root.node_type,
            content_type=root.content_type,
            content=root.content,
            level=root.level,
            attrs=dict(root.attrs),
            children=_filter_excluded_sections(root.children),
        ),
    )
