from __future__ import annotations

import re
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Callable, Protocol

from mousika.llm import LLMClient

from .doc_tree import DocNode, DocTree, NodeType
from .outline_prompts import (
    OutlineExtractionPromptBuilder,
    build_outline_extraction_prompt_builder,
)

_MAX_STAGE_EXTRACTION_ATTEMPTS = 3
_FACT_ID_PATTERN = re.compile(r"^F-\d{3,}$")
_STABLE_FACT_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")


@dataclass(slots=True)
class ScenarioContext:
    compile_id: str
    scenario_hint: str
    description: str


@dataclass(slots=True)
class StepInfo:
    name: str
    source: str


@dataclass(slots=True)
class FactField:
    fact_id: str
    name: str
    source: str
    declared_by_steps: list[str] = field(default_factory=list)
    required_by_needs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Context:
    context_type: str
    content: str
    item_refs: list[str] = field(default_factory=list)
    trace_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Item:
    item_id: str
    block_type: str
    content: str
    attrs: dict[str, Any] = field(default_factory=dict)
    trace_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Step:
    step_id: str
    goal: str
    info: list[StepInfo] = field(default_factory=list)
    item_refs: list[str] = field(default_factory=list)
    trace_refs: list[str] = field(default_factory=list)
    contexts: list[Context] = field(default_factory=list)


@dataclass(slots=True)
class KnowledgeNeed:
    need_id: str
    intent: str
    subject: str
    required_facts: list[str] = field(default_factory=list)
    step_refs: list[str] = field(default_factory=list)
    trace_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Stage:
    stage_id: str
    stage_name: str
    summary: str
    trace_refs: list[str] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    contexts: list[Context] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    knowledge_needs: list[KnowledgeNeed] = field(default_factory=list)


@dataclass(slots=True)
class DocumentOutline:
    doc_id: str
    stages: list[Stage] = field(default_factory=list)
    fact_fields: list[FactField] = field(default_factory=list)


@dataclass(slots=True)
class StageCandidate:
    heading_node_id: str
    heading_text: str
    nodes: list[DocNode] = field(default_factory=list)


@dataclass(slots=True)
class ExtractionArtifacts:
    stage_candidates: list[StageCandidate] = field(default_factory=list)


class OutlineNormalizer(Protocol):
    def extract_stage(
        self,
        *,
        stage: Stage,
        doc_tree: DocTree,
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

    def extract_stage(
        self,
        *,
        stage: Stage,
        doc_tree: DocTree,
    ) -> dict[str, Any]:
        if self._debug_logger is not None:
            self._debug_logger(
                f"stage={stage.stage_id} summary={stage.summary!r} items={len(stage.items)} prompt_build_start"
            )
        spec = self._prompt_builder.build_stage_outline_prompt(
            stage_summary=stage.summary,
            items=stage.items,
            doc_summary=doc_tree.summary,
        )
        if self._debug_logger is not None:
            self._debug_logger(
                f"stage={stage.stage_id} prompt_chars={len(spec.prompt)} instructions_chars={len(spec.instructions or '')} llm_request_start"
            )
        last_result: Any = None
        last_payload: Any = None
        last_validation_error: str | None = None
        for attempt in range(1, _MAX_STAGE_EXTRACTION_ATTEMPTS + 1):
            started_at = perf_counter()
            result = self._client.generate_structured(
                spec.prompt,
                instructions=spec.instructions,
                output_schema=spec.output_schema,
            )
            elapsed_ms = int((perf_counter() - started_at) * 1000)
            if self._debug_logger is not None:
                self._debug_logger(
                    f"stage={stage.stage_id} llm_request_done attempt={attempt}/{_MAX_STAGE_EXTRACTION_ATTEMPTS} elapsed_ms={elapsed_ms} parse_error={result.structured_output_error or 'none'}"
                )
            payload = result.structured_output
            validation_error = _validate_stage_payload(payload)
            if validation_error is None and isinstance(payload, dict):
                if self._debug_logger is not None:
                    step_count = len(payload.get("steps", [])) if isinstance(payload.get("steps"), list) else -1
                    need_count = (
                        len(payload.get("knowledge_needs", []))
                        if isinstance(payload.get("knowledge_needs"), list)
                        else -1
                    )
                    self._debug_logger(
                        f"stage={stage.stage_id} validation=ok steps={step_count} knowledge_needs={need_count}"
                    )
                return payload
            last_result = result
            last_payload = payload
            last_validation_error = validation_error
            if not _should_retry_stage_extraction(result, payload, validation_error):
                break
            if self._debug_logger is not None:
                self._debug_logger(
                    f"stage={stage.stage_id} retrying_empty_structured_output next_attempt={attempt + 1}"
                )

        details: list[str] = [f"stage={stage.stage_id} ({stage.summary})"]
        if last_result is not None and last_result.structured_output_error:
            details.append(f"parse_error={last_result.structured_output_error}")
        if last_validation_error is not None:
            details.append(f"validation_error={last_validation_error}")
        else:
            details.append(f"validation_error=expected dict payload, got {type(last_payload).__name__}")
        raise ValueError("LLM did not return valid structured stage outline output: " + "; ".join(details))


def build_document_outline(
    doc_tree: DocTree,
    *,
    normalizer: OutlineNormalizer | None = None,
    debug_logger: Callable[[str], None] | None = None,
) -> DocumentOutline:
    if normalizer is None:
        raise ValueError("Outline extraction requires an LLM normalizer.")

    stage_candidates = _extract_stage_candidates(doc_tree)
    if debug_logger is not None:
        debug_logger(
            f"doc_id={doc_tree.doc_id} stage_candidates={len(stage_candidates)} root_children={len(doc_tree.root.children)}"
        )
    stages: list[Stage] = []
    for index, candidate in enumerate(stage_candidates, start=1):
        stage_id = f"ST-{index:03d}"
        stage = Stage(
            stage_id=stage_id,
            stage_name=_fallback_stage_name(candidate.heading_text, index),
            summary=candidate.heading_text,
            trace_refs=[candidate.heading_node_id],
            items=_build_stage_items(candidate, stage_id=stage_id),
        )
        if debug_logger is not None:
            debug_logger(
                f"stage={stage_id} heading={candidate.heading_text!r} candidate_nodes={len(candidate.nodes)} built_items={len(stage.items)} normalize_start"
            )
        payload = normalizer.extract_stage(stage=stage, doc_tree=doc_tree)
        stages.append(_apply_stage_payload(stage, payload))
        if debug_logger is not None:
            debug_logger(
                f"stage={stage_id} normalize_done applied_steps={len(stages[-1].steps)} applied_contexts={len(stages[-1].contexts)}"
            )
    fact_fields = _build_fact_fields(stages)
    _canonicalize_knowledge_need_fact_references(stages, fact_fields=fact_fields)
    return DocumentOutline(
        doc_id=doc_tree.doc_id,
        stages=stages,
        fact_fields=fact_fields,
    )


def build_document_outlines(doc_trees: list[DocTree], *, normalizer: OutlineNormalizer | None = None) -> list[DocumentOutline]:
    return [build_document_outline(doc_tree, normalizer=normalizer) for doc_tree in doc_trees]


def extract_outline_artifacts(doc_tree: DocTree) -> ExtractionArtifacts:
    return ExtractionArtifacts(stage_candidates=_extract_stage_candidates(doc_tree))


def _extract_stage_candidates(doc_tree: DocTree) -> list[StageCandidate]:
    stage_candidates: list[StageCandidate] = []
    current_stage: StageCandidate | None = None

    for node in doc_tree.root.children:
        if node.node_type is NodeType.HEADING and node.level == 1:
            current_stage = None
            continue

        if node.node_type is NodeType.HEADING and node.level == 2:
            current_stage = StageCandidate(
                heading_node_id=node.node_id,
                heading_text=(node.content or "").strip(),
            )
            stage_candidates.append(current_stage)
            continue

        if current_stage is not None:
            current_stage.nodes.append(node)

    return stage_candidates


def _build_stage_items(stage_candidate: StageCandidate, *, stage_id: str) -> list[Item]:
    raw_items: list[tuple[str, str, dict[str, Any], list[str]]] = []
    for node in stage_candidate.nodes:
        raw_items.extend(_items_from_node(node))

    items: list[Item] = []
    for index, (block_type, content, attrs, trace_refs) in enumerate(raw_items, start=1):
        if not content.strip() and block_type != "table":
            continue
        items.append(
            Item(
                item_id=f"{stage_id}-IT-{index:03d}",
                block_type=block_type,
                content=content,
                attrs=attrs,
                trace_refs=trace_refs,
            )
        )
    return items


def _items_from_node(node: DocNode) -> list[tuple[str, str, dict[str, Any], list[str]]]:
    if node.node_type is NodeType.PARAGRAPH:
        return [("paragraph", (node.content or "").strip(), {}, [node.node_id])]

    if node.node_type is NodeType.LIST_ITEM:
        parts: list[str] = []
        trace_refs = [node.node_id]
        for child in node.children:
            trace_refs.append(child.node_id)
            if child.node_type is NodeType.PARAGRAPH and child.content:
                parts.append(child.content.strip())
            elif child.node_type in {NodeType.BULLET_LIST, NodeType.ORDERED_LIST, NodeType.QUOTE}:
                nested_items = _items_from_node(child)
                if nested_items:
                    parts.extend(item[1] for item in nested_items if item[1].strip())
        return [("list_item", "\n".join(part for part in parts if part), {}, trace_refs)]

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
                {
                    "headers": headers,
                    "rows": rows,
                    "aligns": list(node.attrs.get("aligns", [])),
                },
                [node.node_id],
            )
        ]

    if node.node_type is NodeType.CODE_BLOCK:
        return [
            (
                "code_block",
                node.content or "",
                {"language": node.attrs.get("lang")},
                [node.node_id],
            )
        ]

    return [
        (
            "other",
            (node.content or "").strip(),
            dict(node.attrs),
            [node.node_id],
        )
    ]


def _apply_stage_payload(stage: Stage, payload: dict[str, Any]) -> Stage:
    items = [
        Item(
            item_id=item.item_id,
            block_type=item.block_type,
            content=item.content,
            attrs=dict(item.attrs),
            trace_refs=list(item.trace_refs),
        )
        for item in stage.items
    ]
    item_id_map = {item.item_id: item for item in items}

    stage_name = _normalize_stage_name_value(payload.get("stage_name")) or stage.stage_name
    stage_contexts = _build_contexts(payload.get("stage_contexts"), item_id_map=item_id_map)
    steps = _build_steps(payload.get("steps"), stage_id=stage.stage_id, item_id_map=item_id_map)
    step_id_map = {step.step_id: step for step in steps}
    knowledge_needs = _build_knowledge_needs(
        payload.get("knowledge_needs"),
        stage_id=stage.stage_id,
        step_id_map=step_id_map,
        item_id_map=item_id_map,
    )

    return Stage(
        stage_id=stage.stage_id,
        stage_name=stage_name,
        summary=stage.summary,
        trace_refs=list(stage.trace_refs),
        items=items,
        contexts=stage_contexts,
        steps=steps,
        knowledge_needs=knowledge_needs,
    )
def _build_contexts(raw_contexts: Any, *, item_id_map: dict[str, Item]) -> list[Context]:
    if not isinstance(raw_contexts, list):
        return []

    contexts: list[Context] = []
    for raw_context in raw_contexts:
        if not isinstance(raw_context, dict):
            continue
        context_type = raw_context.get("context_type")
        content = raw_context.get("content")
        item_refs = _normalize_item_refs(raw_context.get("item_refs"), item_id_map=item_id_map)
        if not isinstance(context_type, str) or context_type not in {
            "expected_output",
            "config_item",
            "reference",
            "note",
        }:
            continue
        if not isinstance(content, str) or not content.strip():
            continue
        contexts.append(
            Context(
                context_type=context_type,
                content=content.strip(),
                item_refs=item_refs,
                trace_refs=_trace_refs_for_item_refs(item_refs, item_id_map=item_id_map),
            )
        )
    return contexts


def _build_steps(raw_steps: Any, *, stage_id: str, item_id_map: dict[str, Item]) -> list[Step]:
    if not isinstance(raw_steps, list):
        return []

    steps: list[Step] = []
    for index, raw_step in enumerate(raw_steps, start=1):
        if not isinstance(raw_step, dict):
            continue
        goal = raw_step.get("goal")
        item_refs = _normalize_item_refs(raw_step.get("item_refs"), item_id_map=item_id_map)
        if not isinstance(goal, str) or not goal.strip():
            continue
        if not item_refs:
            continue
        steps.append(
            Step(
                step_id=f"{stage_id}-SP-{index:03d}",
                goal=goal.strip(),
                info=_build_step_info(raw_step.get("info")),
                item_refs=item_refs,
                trace_refs=_trace_refs_for_item_refs(item_refs, item_id_map=item_id_map),
                contexts=_build_contexts(raw_step.get("contexts"), item_id_map=item_id_map),
            )
        )
    return steps


def _build_step_info(raw_info: Any) -> list[StepInfo]:
    if not isinstance(raw_info, list):
        return []

    info_items: list[StepInfo] = []
    for raw_item in raw_info:
        if not isinstance(raw_item, dict):
            continue
        name = raw_item.get("name")
        source = raw_item.get("source")
        if not isinstance(name, str) or not name.strip():
            continue
        if not isinstance(source, str) or not source.strip():
            continue
        info_items.append(StepInfo(name=name.strip(), source=source.strip()))
    return info_items


def _build_knowledge_needs(
    raw_needs: Any,
    *,
    stage_id: str,
    step_id_map: dict[str, Step],
    item_id_map: dict[str, Item],
) -> list[KnowledgeNeed]:
    if not isinstance(raw_needs, list):
        return []

    knowledge_needs: list[KnowledgeNeed] = []
    for index, raw_need in enumerate(raw_needs, start=1):
        if not isinstance(raw_need, dict):
            continue
        intent = raw_need.get("intent")
        subject = raw_need.get("subject")
        required_facts = raw_need.get("required_facts")
        step_refs = raw_need.get("step_refs")
        if not isinstance(intent, str) or not intent.strip():
            continue
        if not isinstance(subject, str) or not subject.strip():
            continue
        if not isinstance(required_facts, list):
            continue

        normalized_step_refs = [
            step_ref
            for step_ref in step_refs or []
            if isinstance(step_ref, str) and step_ref in step_id_map
        ]
        trace_refs: list[str] = []
        for step_ref in normalized_step_refs:
            trace_refs.extend(step_id_map[step_ref].trace_refs)
        if not normalized_step_refs:
            stage_item_refs = _normalize_item_refs(raw_need.get("item_refs"), item_id_map=item_id_map)
            trace_refs.extend(_trace_refs_for_item_refs(stage_item_refs, item_id_map=item_id_map))

        knowledge_needs.append(
            KnowledgeNeed(
                need_id=f"{stage_id}-KN-{index:03d}",
                intent=intent.strip(),
                subject=subject.strip(),
                required_facts=[str(item).strip() for item in required_facts if str(item).strip()],
                step_refs=normalized_step_refs,
                trace_refs=_dedupe(trace_refs),
            )
        )
    return knowledge_needs


def _build_fact_fields(stages: list[Stage]) -> list[FactField]:
    fact_names: list[str] = []
    fact_sources: dict[str, set[str]] = {}
    declared_by_steps: dict[str, list[str]] = {}
    required_by_needs: dict[str, list[str]] = {}
    fact_ids_by_name: dict[str, str] = {}
    fact_names_by_id: dict[str, str] = {}

    def ensure_fact_name(fact_name: str) -> str:
        fact_id = fact_ids_by_name.get(fact_name)
        if fact_id is not None:
            return fact_id
        fact_names.append(fact_name)
        fact_id = f"F-{len(fact_names):03d}"
        fact_ids_by_name[fact_name] = fact_id
        fact_names_by_id[fact_id] = fact_name
        return fact_id

    for stage in stages:
        for step in stage.steps:
            for info in step.info:
                fact_name = info.name.strip()
                if not fact_name:
                    continue
                ensure_fact_name(fact_name)
                fact_sources.setdefault(fact_name, set()).add(info.source.strip())
                declared_by_steps.setdefault(fact_name, []).append(step.step_id)
        for need in stage.knowledge_needs:
            for fact_reference in need.required_facts:
                normalized_name = _resolve_required_fact_name(
                    fact_reference,
                    fact_ids_by_name=fact_ids_by_name,
                    fact_names_by_id=fact_names_by_id,
                )
                if normalized_name is None:
                    continue
                ensure_fact_name(normalized_name)
                required_by_needs.setdefault(normalized_name, []).append(need.need_id)

    fact_fields: list[FactField] = []
    for fact_name in fact_names:
        fact_fields.append(
            FactField(
                fact_id=fact_ids_by_name[fact_name],
                name=fact_name,
                source=_resolve_fact_source(fact_sources.get(fact_name, set())),
                declared_by_steps=_dedupe(declared_by_steps.get(fact_name, [])),
                required_by_needs=_dedupe(required_by_needs.get(fact_name, [])),
            )
        )
    return fact_fields


def _resolve_fact_source(sources: set[str]) -> str:
    normalized_sources = {source for source in sources if source}
    if not normalized_sources:
        return "unknown"
    if len(normalized_sources) == 1:
        return next(iter(normalized_sources))
    return "mixed"


def _canonicalize_knowledge_need_fact_references(
    stages: list[Stage],
    *,
    fact_fields: list[FactField],
) -> None:
    fact_names_by_id = {fact.fact_id: fact.name for fact in fact_fields}
    fact_ids_by_name = {fact.name: fact.fact_id for fact in fact_fields}

    for stage in stages:
        for need in stage.knowledge_needs:
            canonical_references: list[str] = []
            for fact_reference in need.required_facts:
                normalized_name = _resolve_required_fact_name(
                    fact_reference,
                    fact_ids_by_name=fact_ids_by_name,
                    fact_names_by_id=fact_names_by_id,
                )
                if normalized_name is None:
                    continue
                canonical_references.append(fact_ids_by_name.get(normalized_name, fact_reference))
            need.required_facts = _dedupe(canonical_references)


def _resolve_required_fact_name(
    fact_reference: str,
    *,
    fact_ids_by_name: dict[str, str],
    fact_names_by_id: dict[str, str],
) -> str | None:
    normalized_reference = fact_reference.strip()
    if not normalized_reference:
        return None
    if _FACT_ID_PATTERN.match(normalized_reference):
        return fact_names_by_id.get(normalized_reference)
    if normalized_reference in fact_ids_by_name:
        return normalized_reference
    if _STABLE_FACT_NAME_PATTERN.match(normalized_reference):
        return normalized_reference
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


def _normalize_stage_name_value(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    compact = "_".join(value.strip().lower().split())
    return compact


def _fallback_stage_name(heading_text: str, index: int) -> str:
    normalized = "_".join(heading_text.strip().lower().split())
    if normalized:
        return normalized
    return f"stage_{index:03d}"


def _dedupe(values: list[str]) -> list[str]:
    deduped: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        deduped.append(value)
    return deduped


def _validate_stage_payload(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return f"expected dict payload, got {type(payload).__name__}"

    required_keys = {"stage_name", "stage_contexts", "steps", "knowledge_needs"}
    missing_keys = sorted(required_keys.difference(payload))
    if missing_keys:
        return "missing required keys: " + ", ".join(missing_keys)

    if not isinstance(payload.get("stage_name"), str):
        return f"stage_name must be str, got {type(payload.get('stage_name')).__name__}"
    if not isinstance(payload.get("stage_contexts"), list):
        return f"stage_contexts must be list, got {type(payload.get('stage_contexts')).__name__}"
    if not isinstance(payload.get("steps"), list):
        return f"steps must be list, got {type(payload.get('steps')).__name__}"
    if not isinstance(payload.get("knowledge_needs"), list):
        return f"knowledge_needs must be list, got {type(payload.get('knowledge_needs')).__name__}"
    return None


def _should_retry_stage_extraction(
    result: Any,
    payload: Any,
    validation_error: str | None,
) -> bool:
    if payload is not None:
        return False
    if validation_error not in {None, "expected dict payload, got NoneType"}:
        return False
    parse_error = getattr(result, "structured_output_error", None)
    if not parse_error:
        return False
    normalized_error = str(parse_error).strip().lower()
    return normalized_error == "structured output requested but model returned empty text."


__all__ = [
    "Context",
    "DocumentOutline",
    "ExtractionArtifacts",
    "FactField",
    "Item",
    "KnowledgeNeed",
    "LLMOutlineNormalizer",
    "OutlineNormalizer",
    "ScenarioContext",
    "Stage",
    "StageCandidate",
    "Step",
    "StepInfo",
    "build_document_outline",
    "build_document_outlines",
    "extract_outline_artifacts",
]
