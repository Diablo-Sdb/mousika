from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from mousika.llm import LLMClient

from .outline_prompts import (
    OutlineExtractionPromptBuilder,
    build_outline_extraction_prompt_builder,
)
from .doc_tree import DocNode, DocTree, NodeType


@dataclass(slots=True)
class ScenarioContext:
    compile_id: str
    scenario_hint: str
    description: str


@dataclass(slots=True)
class StageUnit:
    stage_id: str
    stage_name: str
    summary: str
    trace_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class StepInfo:
    name: str
    source: str


@dataclass(slots=True)
class Step:
    stage_id: str
    goal: str
    info: list[StepInfo] = field(default_factory=list)
    trace_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class KnowledgeNeedUnit:
    need_id: str
    step_goal: str
    intent: str
    subject: str
    required_facts: list[str] = field(default_factory=list)
    trace_refs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class DocumentOutline:
    doc_id: str
    stages: list[StageUnit] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    knowledge_needs: list[KnowledgeNeedUnit] = field(default_factory=list)


@dataclass(slots=True)
class StageCandidate:
    heading_node_id: str
    heading_text: str
    nodes: list[DocNode] = field(default_factory=list)


@dataclass(slots=True)
class StepCandidate:
    stage_heading_text: str
    source_node_id: str
    source_text: str


@dataclass(slots=True)
class ExtractionArtifacts:
    stage_candidates: list[StageCandidate] = field(default_factory=list)
    step_candidates: list[StepCandidate] = field(default_factory=list)


class OutlineNormalizer(Protocol):
    def normalize_stage_name(self, *, heading_text: str, doc_tree: DocTree) -> str: ...

    def normalize_step_goal(self, *, step_text: str, stage_candidate: StageCandidate, doc_tree: DocTree) -> str: ...

    def extract_step_info(self, *, step_text: str, stage_candidate: StageCandidate, doc_tree: DocTree) -> list[StepInfo]: ...

    def infer_knowledge_need(self, *, step: Step, doc_tree: DocTree) -> KnowledgeNeedUnit | None: ...


class LLMOutlineNormalizer:
    def __init__(
        self,
        *,
        client: LLMClient,
        prompt_builder: OutlineExtractionPromptBuilder | None = None,
    ) -> None:
        self._client = client
        self._prompt_builder = prompt_builder or build_outline_extraction_prompt_builder()

    def normalize_stage_name(self, *, heading_text: str, doc_tree: DocTree) -> str:
        spec = self._prompt_builder.build_stage_name_prompt(
            heading_text=heading_text,
            doc_summary=doc_tree.summary,
        )
        payload = self._generate_structured_output(spec)
        stage_name = _normalize_stage_name_value(payload.get("stage_name"))
        return stage_name or _fallback_stage_name(heading_text, 1)

    def normalize_step_goal(self, *, step_text: str, stage_candidate: StageCandidate, doc_tree: DocTree) -> str:
        payload = self._build_step_payload(step_text=step_text, stage_candidate=stage_candidate, doc_tree=doc_tree)
        goal = payload.get("goal")
        if isinstance(goal, str) and goal.strip():
            return goal.strip()
        return step_text

    def extract_step_info(self, *, step_text: str, stage_candidate: StageCandidate, doc_tree: DocTree) -> list[StepInfo]:
        payload = self._build_step_payload(step_text=step_text, stage_candidate=stage_candidate, doc_tree=doc_tree)
        info_items = payload.get("info")
        if not isinstance(info_items, list):
            return []
        normalized_items: list[StepInfo] = []
        for item in info_items:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            source = item.get("source")
            if not isinstance(name, str) or not name.strip():
                continue
            if not isinstance(source, str) or not source.strip():
                continue
            normalized_items.append(StepInfo(name=name.strip(), source=source.strip()))
        return normalized_items

    def infer_knowledge_need(self, *, step: Step, doc_tree: DocTree) -> KnowledgeNeedUnit | None:
        spec = self._prompt_builder.build_knowledge_need_prompt(
            step_goal=step.goal,
            doc_summary=doc_tree.summary,
            step_info_names=[item.name for item in step.info],
        )
        payload = self._generate_structured_output(spec)
        intent = payload.get("intent")
        subject = payload.get("subject")
        required_facts = payload.get("required_facts")
        if not isinstance(intent, str) or not intent.strip():
            return None
        if not isinstance(subject, str) or not subject.strip():
            return None
        if not isinstance(required_facts, list):
            return None
        return KnowledgeNeedUnit(
            need_id="",
            step_goal=step.goal,
            intent=intent.strip(),
            subject=subject.strip(),
            required_facts=[str(item).strip() for item in required_facts if str(item).strip()],
            trace_refs=list(step.trace_refs),
        )

    def _build_step_payload(self, *, step_text: str, stage_candidate: StageCandidate, doc_tree: DocTree) -> dict[str, Any]:
        spec = self._prompt_builder.build_step_goal_prompt(
            stage_heading_text=stage_candidate.heading_text,
            step_text=step_text,
            doc_summary=doc_tree.summary,
            sibling_texts=_collect_stage_sibling_texts(stage_candidate),
        )
        return self._generate_structured_output(spec)

    def _generate_structured_output(self, spec: Any) -> dict[str, Any]:
        result = self._client.generate_structured(
            spec.prompt,
            instructions=spec.instructions,
            output_schema=spec.output_schema,
        )
        structured_output = result.structured_output
        if isinstance(structured_output, dict):
            return structured_output
        return {}


def build_document_outline(doc_tree: DocTree, *, normalizer: OutlineNormalizer | None = None) -> DocumentOutline:
    artifacts = extract_outline_artifacts(doc_tree)
    stages = _build_stage_units(artifacts.stage_candidates, doc_tree=doc_tree, normalizer=normalizer)
    steps = _build_steps(
        artifacts.step_candidates,
        stages=stages,
        stage_candidates=artifacts.stage_candidates,
        doc_tree=doc_tree,
        normalizer=normalizer,
    )
    knowledge_needs = _build_knowledge_needs(steps, doc_tree=doc_tree, normalizer=normalizer)
    return DocumentOutline(
        doc_id=doc_tree.doc_id,
        stages=stages,
        steps=steps,
        knowledge_needs=knowledge_needs,
    )


def build_document_outlines(doc_trees: list[DocTree], *, normalizer: OutlineNormalizer | None = None) -> list[DocumentOutline]:
    return [build_document_outline(doc_tree, normalizer=normalizer) for doc_tree in doc_trees]


def extract_outline_artifacts(doc_tree: DocTree) -> ExtractionArtifacts:
    stage_candidates = _extract_stage_candidates(doc_tree)
    step_candidates = _extract_step_candidates(stage_candidates)
    return ExtractionArtifacts(stage_candidates=stage_candidates, step_candidates=step_candidates)


def _extract_stage_candidates(doc_tree: DocTree) -> list[StageCandidate]:
    stage_candidates: list[StageCandidate] = []
    current_stage: StageCandidate | None = None

    for node in doc_tree.root.children:
        if node.node_type is NodeType.HEADING and node.level == 2:
            current_stage = StageCandidate(
                heading_node_id=node.node_id,
                heading_text=(node.content or "").strip(),
            )
            stage_candidates.append(current_stage)
            continue

        if current_stage is None:
            continue

        current_stage.nodes.append(node)

    return stage_candidates


def _extract_step_candidates(stage_candidates: list[StageCandidate]) -> list[StepCandidate]:
    step_candidates: list[StepCandidate] = []
    for stage_candidate in stage_candidates:
        for node in stage_candidate.nodes:
            step_candidates.extend(_step_candidates_from_node(node, stage_candidate.heading_text))
    return step_candidates


def _step_candidates_from_node(node: DocNode, stage_heading_text: str) -> list[StepCandidate]:
    step_candidates: list[StepCandidate] = []

    if node.node_type is NodeType.PARAGRAPH and node.content:
        step_candidates.append(
            StepCandidate(
                stage_heading_text=stage_heading_text,
                source_node_id=node.node_id,
                source_text=node.content.strip(),
            )
        )
        return step_candidates

    if node.node_type is NodeType.LIST_ITEM:
        for child in node.children:
            if child.node_type is NodeType.PARAGRAPH and child.content:
                step_candidates.append(
                    StepCandidate(
                        stage_heading_text=stage_heading_text,
                        source_node_id=child.node_id,
                        source_text=child.content.strip(),
                    )
                )
        return step_candidates

    if node.node_type in {NodeType.BULLET_LIST, NodeType.ORDERED_LIST, NodeType.QUOTE}:
        for child in node.children:
            step_candidates.extend(_step_candidates_from_node(child, stage_heading_text))

    return step_candidates


def _build_stage_units(
    stage_candidates: list[StageCandidate],
    *,
    doc_tree: DocTree,
    normalizer: OutlineNormalizer | None,
) -> list[StageUnit]:
    stages: list[StageUnit] = []
    for index, candidate in enumerate(stage_candidates, start=1):
        stage_name = _fallback_stage_name(candidate.heading_text, index)
        if normalizer is not None:
            stage_name = normalizer.normalize_stage_name(heading_text=candidate.heading_text, doc_tree=doc_tree)
        stages.append(
            StageUnit(
                stage_id=f"ST-{index:03d}",
                stage_name=stage_name,
                summary=candidate.heading_text,
                trace_refs=[candidate.heading_node_id],
            )
        )
    return stages


def _build_steps(
    step_candidates: list[StepCandidate],
    *,
    stages: list[StageUnit],
    stage_candidates: list[StageCandidate],
    doc_tree: DocTree,
    normalizer: OutlineNormalizer | None,
) -> list[Step]:
    stage_id_by_heading = {
        candidate.heading_text: stage.stage_id
        for candidate, stage in zip(stage_candidates, stages, strict=False)
    }
    steps: list[Step] = []
    for candidate in step_candidates:
        goal = candidate.source_text
        info: list[StepInfo] = []
        if normalizer is not None:
            stage_candidate = _find_stage_candidate(stage_candidates, candidate.stage_heading_text)
            if stage_candidate is not None:
                goal = normalizer.normalize_step_goal(
                    step_text=candidate.source_text,
                    stage_candidate=stage_candidate,
                    doc_tree=doc_tree,
                )
                if hasattr(normalizer, "extract_step_info"):
                    info = normalizer.extract_step_info(
                        step_text=candidate.source_text,
                        stage_candidate=stage_candidate,
                        doc_tree=doc_tree,
                    )
        steps.append(
            Step(
                stage_id=stage_id_by_heading[candidate.stage_heading_text],
                goal=goal,
                info=info,
                trace_refs=[candidate.source_node_id],
            )
        )
    return steps


def _build_knowledge_needs(
    steps: list[Step],
    *,
    doc_tree: DocTree,
    normalizer: OutlineNormalizer | None,
) -> list[KnowledgeNeedUnit]:
    knowledge_needs: list[KnowledgeNeedUnit] = []
    if normalizer is None:
        return knowledge_needs

    for index, step in enumerate(steps, start=1):
        knowledge_need = normalizer.infer_knowledge_need(step=step, doc_tree=doc_tree)
        if knowledge_need is None:
            continue
        if not knowledge_need.need_id:
            knowledge_need.need_id = f"KN-{index:03d}"
        if not knowledge_need.trace_refs:
            knowledge_need.trace_refs = list(step.trace_refs)
        knowledge_needs.append(knowledge_need)
    return knowledge_needs


def _find_stage_candidate(stage_candidates: list[StageCandidate], heading_text: str) -> StageCandidate | None:
    for candidate in stage_candidates:
        if candidate.heading_text == heading_text:
            return candidate
    return None


def _fallback_stage_name(heading_text: str, index: int) -> str:
    normalized = "_".join(heading_text.strip().lower().split())
    if normalized:
        return normalized
    return f"stage_{index:03d}"


def _normalize_stage_name_value(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    compact = "_".join(value.strip().lower().split())
    return compact


def _collect_stage_sibling_texts(stage_candidate: StageCandidate) -> list[str]:
    texts: list[str] = []
    for node in stage_candidate.nodes:
        texts.extend(_node_candidate_texts(node))
    return texts


def _node_candidate_texts(node: DocNode) -> list[str]:
    texts: list[str] = []
    if node.node_type is NodeType.PARAGRAPH and node.content:
        texts.append(node.content.strip())
        return texts
    if node.node_type is NodeType.LIST_ITEM:
        for child in node.children:
            if child.node_type is NodeType.PARAGRAPH and child.content:
                texts.append(child.content.strip())
        return texts
    if node.node_type in {NodeType.BULLET_LIST, NodeType.ORDERED_LIST, NodeType.QUOTE}:
        for child in node.children:
            texts.extend(_node_candidate_texts(child))
    return texts


__all__ = [
    "DocumentOutline",
    "ExtractionArtifacts",
    "KnowledgeNeedUnit",
    "LLMOutlineNormalizer",
    "OutlineNormalizer",
    "ScenarioContext",
    "StageCandidate",
    "StageUnit",
    "Step",
    "StepCandidate",
    "StepInfo",
    "build_document_outline",
    "build_document_outlines",
    "extract_outline_artifacts",
]
