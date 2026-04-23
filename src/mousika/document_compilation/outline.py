from __future__ import annotations

from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Callable, Protocol

from mousika.llm import LLMClient

from .doc_tree import DocNode, DocTree, NodeType
from .outline_prompts import DOCUMENT_OUTLINE_OUTPUT_SCHEMA, OutlineExtractionPromptBuilder, build_outline_extraction_prompt_builder

_MAX_DOCUMENT_OUTLINE_ATTEMPTS = 3


@dataclass(slots=True)
class Item:
    item_id: str
    block_type: str
    content: str
    attrs: dict[str, Any] = field(default_factory=dict)
    trace_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Requirement:
    requirement_id: str
    name: str
    description: str
    required: bool
    section_refs: list[str] = field(default_factory=list)
    trace_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Deliverable:
    deliverable_id: str
    name: str
    description: str
    section_refs: list[str] = field(default_factory=list)
    trace_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class OutlineSection:
    section_id: str
    title: str
    purpose: str = ""
    items: list[Item] = field(default_factory=list)
    requirements: list[Requirement] = field(default_factory=list)
    deliverables: list[Deliverable] = field(default_factory=list)


@dataclass(slots=True)
class OutlineSectionOverview:
    section_id: str
    title: str


@dataclass(slots=True)
class DocumentOutline:
    doc_id: str
    section_overview: list[OutlineSectionOverview] = field(default_factory=list)
    sections: list[OutlineSection] = field(default_factory=list)


@dataclass(slots=True)
class SectionCandidate:
    heading_node_id: str
    heading_text: str
    nodes: list[DocNode] = field(default_factory=list)


@dataclass(slots=True)
class ExtractionArtifacts:
    section_candidates: list[SectionCandidate] = field(default_factory=list)


class OutlineNormalizer(Protocol):
    def extract_document(
        self,
        *,
        doc_tree: DocTree,
        section_candidates: list[SectionCandidate],
    ) -> dict[str, Any]: ...


class LLMOutlineNormalizer:
    def __init__(
        self,
        *,
        client: LLMClient,
        prompt_builder: OutlineExtractionPromptBuilder | None = None,
        debug_logger: Callable[[str], None] | None = None,
    ) -> None:
        self._client = client
        self._prompt_builder = prompt_builder or build_outline_extraction_prompt_builder()
        self._debug_logger = debug_logger

    def extract_document(
        self,
        *,
        doc_tree: DocTree,
        section_candidates: list[SectionCandidate],
    ) -> dict[str, Any]:
        spec = self._prompt_builder.build_document_outline_prompt(
            doc_summary=doc_tree.summary,
            serialized_section_candidates=[
                _serialize_section_candidate(candidate, index=index)
                for index, candidate in enumerate(section_candidates, start=1)
            ],
        )
        if self._debug_logger is not None:
            total_items = sum(
                len(_build_section_items(candidate, section_id=f"SEC-{index:03d}"))
                for index, candidate in enumerate(section_candidates, start=1)
            )
            self._debug_logger(
                " ".join(
                    [
                        f"doc_id={doc_tree.doc_id!r}",
                        f"section_candidates={len(section_candidates)}",
                        f"total_items={total_items}",
                        f"prompt_chars={len(spec.prompt)}",
                        f"instructions_chars={len(spec.instructions or '')}",
                        "llm_request_start",
                    ]
                )
            )

        last_payload: Any = None
        last_error: str | None = None
        for attempt in range(1, _MAX_DOCUMENT_OUTLINE_ATTEMPTS + 1):
            started_at = perf_counter()
            result = self._client.generate_structured(
                spec.prompt,
                instructions=spec.instructions,
                output_schema=spec.output_schema,
            )
            elapsed_ms = int((perf_counter() - started_at) * 1000)
            if self._debug_logger is not None:
                self._debug_logger(
                    " ".join(
                        [
                            f"doc_id={doc_tree.doc_id!r}",
                            f"attempt={attempt}/{_MAX_DOCUMENT_OUTLINE_ATTEMPTS}",
                            f"elapsed_ms={elapsed_ms}",
                            f"finish_reason={result.finish_reason or 'none'}",
                            f"error_kind={result.error_kind or 'none'}",
                            f"error_message={(result.error_message or 'none').replace(' ', '_')}",
                            f"parse_error={getattr(result, 'structured_output_error', None) or 'none'}",
                            "llm_request_done",
                        ]
                    )
                )
            payload = result.structured_output
            error = _validate_document_payload(payload)
            if error is None and isinstance(payload, dict):
                if self._debug_logger is not None:
                    self._debug_logger(
                        " ".join(
                            [
                                f"doc_id={doc_tree.doc_id!r}",
                                f"sections={len(payload.get('sections', []))}",
                                "validation=ok",
                            ]
                        )
                    )
                return payload
            last_payload = payload
            last_error = error
            if self._debug_logger is not None:
                self._debug_logger(
                    " ".join(
                        [
                            f"doc_id={doc_tree.doc_id!r}",
                            f"attempt={attempt}/{_MAX_DOCUMENT_OUTLINE_ATTEMPTS}",
                            f"payload_type={type(payload).__name__}",
                            f"validation_error={error or 'none'}",
                            "validation=failed",
                        ]
                    )
                )
            if payload is not None:
                break

        raise ValueError(
            "LLM did not return valid structured document outline output: "
            f"doc_id={doc_tree.doc_id}; "
            f"validation_error={last_error or f'expected dict payload, got {type(last_payload).__name__}'}"
        )


def build_document_outline(
    doc_tree: DocTree,
    *,
    normalizer: OutlineNormalizer | None = None,
    debug_logger: Callable[[str], None] | None = None,
) -> DocumentOutline:
    if normalizer is None:
        raise ValueError("Outline extraction requires an LLM normalizer.")

    section_candidates = _extract_section_candidates(doc_tree)
    if debug_logger is not None:
        debug_logger(f"doc_id={doc_tree.doc_id!r} section_candidates={len(section_candidates)} normalize_start")
    payload = normalizer.extract_document(doc_tree=doc_tree, section_candidates=section_candidates)
    outline = _apply_document_payload(doc_tree=doc_tree, section_candidates=section_candidates, payload=payload)
    if debug_logger is not None:
        debug_logger(
            " ".join(
                [
                    f"doc_id={doc_tree.doc_id!r}",
                    f"sections={len(outline.sections)}",
                    f"items={sum(len(section.items) for section in outline.sections)}",
                    "normalize_done",
                ]
            )
        )
    return outline


def build_document_outlines(
    doc_trees: list[DocTree],
    *,
    normalizer: OutlineNormalizer | None = None,
) -> list[DocumentOutline]:
    return [build_document_outline(doc_tree, normalizer=normalizer) for doc_tree in doc_trees]


def extract_outline_artifacts(doc_tree: DocTree) -> ExtractionArtifacts:
    return ExtractionArtifacts(section_candidates=_extract_section_candidates(doc_tree))


def _extract_section_candidates(doc_tree: DocTree) -> list[SectionCandidate]:
    section_candidates: list[SectionCandidate] = []
    current_section: SectionCandidate | None = None
    for node in doc_tree.root.children:
        if node.node_type is NodeType.HEADING and node.level == 1:
            current_section = None
            continue
        if node.node_type is NodeType.HEADING and node.level == 2:
            current_section = SectionCandidate(
                heading_node_id=node.node_id,
                heading_text=(node.content or "").strip(),
            )
            section_candidates.append(current_section)
            continue
        if current_section is not None:
            current_section.nodes.append(node)
    return section_candidates


def _build_section_items(candidate: SectionCandidate, *, section_id: str) -> list[Item]:
    raw_items: list[tuple[str, str, dict[str, Any], list[str]]] = []
    for node in candidate.nodes:
        raw_items.extend(_items_from_node(node))
    items: list[Item] = []
    for index, (block_type, content, attrs, trace_refs) in enumerate(raw_items, start=1):
        if not content.strip() and block_type != "table":
            continue
        items.append(
            Item(
                item_id=f"{section_id}-IT-{index:03d}",
                block_type=block_type,
                content=content,
                attrs=attrs,
                trace_refs=trace_refs,
            )
        )
    return items


def _items_from_node(node: DocNode) -> list[tuple[str, str, dict[str, Any], list[str]]]:
    if node.node_type is NodeType.PARAGRAPH:
        return [("text", (node.content or "").strip(), {}, [node.node_id])]
    if node.node_type is NodeType.LIST_ITEM:
        parts: list[str] = []
        trace_refs = [node.node_id]
        for child in node.children:
            trace_refs.append(child.node_id)
            if child.node_type is NodeType.PARAGRAPH and child.content:
                parts.append(child.content.strip())
            elif child.node_type in {NodeType.BULLET_LIST, NodeType.ORDERED_LIST, NodeType.QUOTE}:
                parts.extend(item[1] for item in _items_from_node(child) if item[1].strip())
        return [("text", "\n".join(part for part in parts if part), {}, trace_refs)]
    if node.node_type in {NodeType.BULLET_LIST, NodeType.ORDERED_LIST, NodeType.QUOTE}:
        items: list[tuple[str, str, dict[str, Any], list[str]]] = []
        for child in node.children:
            items.extend(_items_from_node(child))
        return items
    if node.node_type is NodeType.TABLE:
        headers = list(node.attrs.get("headers", []))
        rows = list(node.attrs.get("rows", []))
        lines: list[str] = []
        if headers:
            lines.append(" | ".join(str(header) for header in headers))
        for row in rows:
            lines.append(" | ".join(str(cell) for cell in row))
        return [
            (
                "table",
                "\n".join(lines),
                {"headers": headers, "rows": rows, "aligns": list(node.attrs.get("aligns", []))},
                [node.node_id],
            )
        ]
    if node.node_type is NodeType.CODE_BLOCK:
        return [("command", node.content or "", {"language": node.attrs.get("lang")}, [node.node_id])]
    return [("fact", (node.content or "").strip(), dict(node.attrs), [node.node_id])]


def _apply_document_payload(
    *,
    doc_tree: DocTree,
    section_candidates: list[SectionCandidate],
    payload: dict[str, Any],
) -> DocumentOutline:
    candidate_map: dict[str, OutlineSection] = {}
    for index, candidate in enumerate(section_candidates, start=1):
        section_id = f"SEC-{index:03d}"
        candidate_map[section_id] = OutlineSection(
            section_id=section_id,
            title=(candidate.heading_text or "").strip(),
            purpose="",
            items=_build_section_items(candidate, section_id=section_id),
        )
    sections = _build_outline_sections(payload.get("sections"), candidate_map=candidate_map)
    return DocumentOutline(
        doc_id=doc_tree.doc_id,
        section_overview=[
            OutlineSectionOverview(section_id=section.section_id, title=section.title)
            for section in sections
        ],
        sections=sections,
    )


def _build_outline_sections(raw_sections: Any, *, candidate_map: dict[str, OutlineSection]) -> list[OutlineSection]:
    if not isinstance(raw_sections, list):
        return []
    sections: list[OutlineSection] = []
    for index, raw_section in enumerate(raw_sections, start=1):
        if not isinstance(raw_section, dict):
            continue
        section_id = f"SEC-{index:03d}"
        candidate = candidate_map.get(section_id)
        if candidate is None:
            continue
        item_id_map = {item.item_id: item for item in candidate.items}
        title = str(raw_section.get("title") or candidate.title).strip() or candidate.title
        purpose = str(raw_section.get("purpose") or "").strip()
        requirements = _build_section_requirements(raw_section.get("requirements"), section_id=section_id, item_id_map=item_id_map)
        deliverables = _build_section_deliverables(raw_section.get("deliverables"), section_id=section_id, item_id_map=item_id_map)
        sections.append(
            OutlineSection(
                section_id=section_id,
                title=title,
                purpose=purpose,
                items=list(candidate.items),
                requirements=requirements,
                deliverables=deliverables,
            )
        )
    return sections


def _build_section_requirements(
    raw_requirements: Any,
    *,
    section_id: str,
    item_id_map: dict[str, Item],
) -> list[Requirement]:
    if not isinstance(raw_requirements, list):
        return []
    requirements: list[Requirement] = []
    for raw_requirement in raw_requirements:
        if not isinstance(raw_requirement, dict):
            continue
        name = raw_requirement.get("name")
        description = raw_requirement.get("description")
        required = raw_requirement.get("required")
        if not isinstance(name, str) or not name.strip():
            continue
        if not isinstance(description, str) or not description.strip():
            continue
        if not isinstance(required, bool):
            continue
        item_refs = _normalize_item_refs(raw_requirement.get("item_refs"), item_id_map=item_id_map)
        requirements.append(
            Requirement(
                requirement_id=f"{section_id}-REQ-{len(requirements) + 1:03d}",
                name=name.strip(),
                description=description.strip(),
                required=required,
                section_refs=[section_id],
                trace_refs=_trace_refs_for_item_refs(item_refs, item_id_map=item_id_map),
            )
        )
    return requirements


def _build_section_deliverables(
    raw_deliverables: Any,
    *,
    section_id: str,
    item_id_map: dict[str, Item],
) -> list[Deliverable]:
    if not isinstance(raw_deliverables, list):
        return []
    deliverables: list[Deliverable] = []
    for raw_deliverable in raw_deliverables:
        if not isinstance(raw_deliverable, dict):
            continue
        name = raw_deliverable.get("name")
        description = raw_deliverable.get("description")
        if not isinstance(name, str) or not name.strip():
            continue
        if not isinstance(description, str) or not description.strip():
            continue
        item_refs = _normalize_item_refs(raw_deliverable.get("item_refs"), item_id_map=item_id_map)
        deliverables.append(
            Deliverable(
                deliverable_id=f"{section_id}-DEL-{len(deliverables) + 1:03d}",
                name=name.strip(),
                description=description.strip(),
                section_refs=[section_id],
                trace_refs=_trace_refs_for_item_refs(item_refs, item_id_map=item_id_map),
            )
        )
    return deliverables


def _serialize_prompt_item(item: Item) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "item_id": item.item_id,
        "block_type": item.block_type,
        "content": item.content,
    }
    if item.attrs:
        payload["attrs"] = item.attrs
    if item.trace_refs:
        payload["trace_refs"] = item.trace_refs
    return payload


def _serialize_section_candidate(candidate: SectionCandidate, *, index: int) -> dict[str, Any]:
    section_id = f"SEC-{index:03d}"
    return {
        "section_id": section_id,
        "title": candidate.heading_text,
        "heading_node_id": candidate.heading_node_id,
        "items": [_serialize_prompt_item(item) for item in _build_section_items(candidate, section_id=section_id)],
    }


def _validate_document_payload(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return f"expected dict payload, got {type(payload).__name__}"
    if not isinstance(payload.get("sections"), list):
        return f"sections must be list, got {type(payload.get('sections')).__name__}"
    return None


def _normalize_item_refs(raw_item_refs: Any, *, item_id_map: dict[str, Item]) -> list[str]:
    if not isinstance(raw_item_refs, list):
        return []
    return [item_ref for item_ref in raw_item_refs if isinstance(item_ref, str) and item_ref in item_id_map]


def _trace_refs_for_item_refs(item_refs: list[str], *, item_id_map: dict[str, Item]) -> list[str]:
    trace_refs: list[str] = []
    for item_ref in item_refs:
        trace_refs.extend(item_id_map[item_ref].trace_refs)
    return _dedupe(trace_refs)


def _dedupe(values: list[str]) -> list[str]:
    deduped: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        deduped.append(value)
    return deduped


__all__ = [
    "Deliverable",
    "DocumentOutline",
    "ExtractionArtifacts",
    "Item",
    "LLMOutlineNormalizer",
    "OutlineNormalizer",
    "OutlineSection",
    "OutlineSectionOverview",
    "Requirement",
    "SectionCandidate",
    "build_document_outline",
    "build_document_outlines",
    "extract_outline_artifacts",
]
