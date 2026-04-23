from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mousika.llm import PromptBuilder, PromptSection, PromptSpec

DEFAULT_DOMAIN_REFERENCE_PATHS = (
    ("巨杉产品核心概念词典", Path(__file__).resolve().parents[3] / "docs" / "samples" / "巨杉产品核心概念词典.md"),
    ("巨杉生产系统概念介绍", Path(__file__).resolve().parents[3] / "docs" / "samples" / "巨杉生产系统概念介绍.md"),
)

DOCUMENT_OUTLINE_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "purpose": {"type": "string"},
                    "item_refs": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "requirements": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "description": {"type": "string"},
                                "required": {"type": "boolean"},
                                "item_refs": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "required": ["name", "description", "required", "item_refs"],
                            "additionalProperties": False,
                        },
                    },
                    "deliverables": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "description": {"type": "string"},
                                "item_refs": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "required": ["name", "description", "item_refs"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["title", "purpose", "item_refs", "requirements", "deliverables"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["sections"],
    "additionalProperties": False,
}


class OutlineExtractionPromptBuilder:
    def __init__(
        self,
        *,
        builder: PromptBuilder | None = None,
        scenario_hint: str | None = None,
        scenario_description: str | None = None,
        domain_name: str | None = None,
        domain_concepts: str | None = None,
        domain_reference_paths: tuple[tuple[str, Path], ...] | None = None,
    ) -> None:
        self._scenario_hint = scenario_hint
        self._scenario_description = scenario_description
        self._domain_name = domain_name or "SequoiaDB"
        self._domain_concepts = domain_concepts
        self._domain_reference_paths = (
            domain_reference_paths if domain_reference_paths is not None else DEFAULT_DOMAIN_REFERENCE_PATHS
        )
        self._builder = builder or self._build_default_builder()

    def _build_default_builder(self) -> PromptBuilder:
        builder = (
            PromptBuilder()
            .with_system_section(
                "Role",
                (
                    "You extract reusable document outlines from implementation documents. "
                    "Keep only the minimum reusable structure: sections, items, requirements, purposes, and deliverables."
                ),
            )
            .with_system_section(
                "Boundary",
                (
                    "Do not emit workflow engines, step graphs, knowledge-need objects, or source attribution for requirements. "
                    "The output must stay at the outline layer only."
                ),
            )
            .with_system_section(
                "Interpretation First",
                (
                    "Read the complete document structure before interpreting any section. "
                    "Do not decide section meaning from headings alone when the body changes the meaning."
                ),
            )
            .with_system_section(
                "Section Rules",
                "Preserve the section title and infer the section purpose from the full content, not from headings alone.",
            )
            .with_system_section(
                "Requirement And Deliverable Rules",
                (
                    "Requirements are the information, constraints, or prerequisites needed for a section to achieve its purpose. "
                    "Deliverables are self-contained designs, plans, scripts, commands, mappings, or check procedures that must be produced to achieve the section purpose. "
                    "A valid deliverable must be able to independently complete a task or sub-task. "
                    "A deliverable must not be a simple description, restatement, or display of requirements alone. "
                    "Do not emit statuses, runtime states, verification results, execution outcomes, or changed-state observations as deliverables. "
                    "If the section purpose could already be satisfied by only citing or showing existing requirements, do not emit a deliverable for that content. "
                    "Every section must include a purpose statement, even for background sections whose purpose is to help the reader understand the current state. "
                    "Reuse the same requirement or deliverable name across sections when the meaning is the same."
                ),
            )
            .with_system_section(
                "Domain Instruction Priority",
                (
                    "When implementation wording is ambiguous, prefer the bundled domain references over local shorthand. "
                    "Keep SequoiaDB product, cluster role, topology, storage, and SCM terminology stable across sections and outline terms."
                ),
            )
            .with_developer_section(
                "Contract",
                (
                    "Return strict JSON matching the schema. "
                    "Do not emit commentary. "
                    "Do not wrap JSON in markdown. "
                    "Use item_ids exactly as provided in item_refs."
                ),
            )
        )
        if self._domain_concepts:
            builder = builder.with_system_section(f"{self._domain_name} Core Concepts", self._domain_concepts)
        for title, path in self._domain_reference_paths:
            content = _read_text_if_exists(path)
            if content:
                builder = builder.with_system_section(title, content)
        return builder

    def build_document_outline_prompt(
        self,
        *,
        doc_summary: str | None,
        serialized_section_candidates: list[dict[str, Any]],
    ) -> PromptSpec:
        context_sections: list[PromptSection] = []
        if self._scenario_hint:
            context_sections.append(PromptSection(title="Scenario Hint", content=self._scenario_hint))
        if self._scenario_description:
            context_sections.append(PromptSection(title="Scenario Description", content=self._scenario_description))
        if doc_summary:
            context_sections.append(PromptSection(title="Document Summary", content=doc_summary))
        context_sections.extend(
            [
                PromptSection(
                    title="Document Structure JSON",
                    content=json.dumps(serialized_section_candidates, ensure_ascii=False, indent=2),
                ),
                PromptSection(
                    title="Extraction Rules",
                    content=(
                        "1. Read the complete document structure before classifying any section.\n"
                        "2. Return one reusable document outline for the entire document.\n"
                        "3. For each section, identify its requirements, purpose, and deliverables.\n"
                        "4. Requirements are prerequisites, constraints, facts, or parameters needed to achieve the section purpose.\n"
                        "5. A deliverable is required only when the section must produce a self-contained design, plan, script, command, mapping, or check procedure to fulfill its purpose.\n"
                        "6. Each deliverable must independently complete a task or sub-task.\n"
                        "7. Do not treat simple descriptions, summaries, or displays of requirements as deliverables.\n"
                        "8. Do not emit statuses, runtime states, verification results, execution outcomes, or changed-state observations as deliverables.\n"
                        "9. If quoting or showing the requirements alone would already satisfy the section purpose, do not emit a deliverable for that content.\n"
                        "10. Every section purpose must state what the section is trying to achieve; background sections should state the understanding they provide.\n"
                        "11. Use item_ids exactly as provided in item_refs.\n"
                        "12. Reuse the same requirement or deliverable name across sections when the meaning is the same.\n"
                        "13. Prefer design-layer requirements and deliverables over low-level execution trivia.\n"
                        "14. Do not create workflow steps or dependency graphs."
                    ),
                ),
            ]
        )
        return self._builder.build(
            task=(
                "Extract a reusable outline from the complete implementation document. "
                "Return only sections, section items, section requirements, section purposes, and section deliverables for the whole document."
            ),
            context_sections=context_sections,
            output_schema=DOCUMENT_OUTLINE_OUTPUT_SCHEMA,
        )


def build_outline_extraction_prompt_builder(
    *,
    scenario_hint: str | None = None,
    scenario_description: str | None = None,
    domain_name: str | None = None,
    domain_concepts: str | None = None,
    domain_reference_paths: tuple[tuple[str, Path], ...] | None = None,
) -> OutlineExtractionPromptBuilder:
    return OutlineExtractionPromptBuilder(
        scenario_hint=scenario_hint,
        scenario_description=scenario_description,
        domain_name=domain_name,
        domain_concepts=domain_concepts,
        domain_reference_paths=domain_reference_paths,
    )


def _read_text_if_exists(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


__all__ = [
    "DOCUMENT_OUTLINE_OUTPUT_SCHEMA",
    "OutlineExtractionPromptBuilder",
    "build_outline_extraction_prompt_builder",
]
