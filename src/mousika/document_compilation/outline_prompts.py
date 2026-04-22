from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from mousika.llm.prompts import PromptBuilder, PromptSection, PromptSpec


OUTLINE_INFO_SOURCES = ("input", "kb", "derived")
OUTLINE_CONTEXT_TYPES = ("expected_output", "config_item", "reference", "note")
OUTLINE_CONTENT_ROLES = (
    "input",
    "human_output",
    "system_output",
    "goal",
    "reference",
    "constraint",
    "action",
    "other",
)
TABLE_FULL_ROWS_THRESHOLD = 8
_DEFAULT_DOMAIN_REFERENCE_PATHS = (
    ("巨杉产品核心概念词典", Path(__file__).resolve().parents[3] / "docs" / "samples" / "巨杉产品核心概念词典.md"),
    ("巨杉生产系统概念介绍", Path(__file__).resolve().parents[3] / "docs" / "samples" / "巨杉生产系统概念介绍.md"),
)

_STAGE_OUTLINE_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "stage_name": {"type": "string"},
        "item_semantics": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "string"},
                    "content_role": {"type": "string", "enum": list(OUTLINE_CONTENT_ROLES)},
                },
                "required": ["item_id", "content_role"],
                "additionalProperties": False,
            },
        },
        "stage_contexts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "context_type": {"type": "string", "enum": list(OUTLINE_CONTEXT_TYPES)},
                    "content": {"type": "string"},
                    "item_refs": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": ["context_type", "content", "item_refs"],
                "additionalProperties": False,
            },
        },
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "goal": {"type": "string"},
                    "item_refs": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "info": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "source": {"type": "string", "enum": list(OUTLINE_INFO_SOURCES)},
                            },
                            "required": ["name", "source"],
                            "additionalProperties": False,
                        },
                    },
                    "contexts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "context_type": {"type": "string", "enum": list(OUTLINE_CONTEXT_TYPES)},
                                "content": {"type": "string"},
                                "item_refs": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "required": ["context_type", "content", "item_refs"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["goal", "item_refs", "info", "contexts"],
                "additionalProperties": False,
            },
        },
        "knowledge_needs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "intent": {"type": "string"},
                    "subject": {"type": "string"},
                    "required_facts": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "step_refs": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "item_refs": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": ["intent", "subject", "required_facts", "step_refs", "item_refs"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["stage_name", "item_semantics", "stage_contexts", "steps", "knowledge_needs"],
    "additionalProperties": False,
}


class OutlineExtractionPromptBuilder:
    def __init__(
        self,
        *,
        builder: PromptBuilder,
        scenario_hint: str | None = None,
        scenario_description: str | None = None,
    ) -> None:
        self._builder = builder
        self._scenario_hint = scenario_hint
        self._scenario_description = scenario_description

    def build_stage_outline_prompt(
        self,
        *,
        stage_summary: str,
        items: list[object],
        doc_summary: str | None = None,
    ) -> PromptSpec:
        rendered_items = [_serialize_prompt_item(item) for item in items]

        context_sections = self._build_document_context_sections(doc_summary=doc_summary)
        context_sections.extend(
            [
                PromptSection(title="Stage Heading", content=stage_summary),
                PromptSection(
                    title="Stage Items JSON",
                    content=json.dumps(rendered_items, ensure_ascii=False, indent=2),
                ),
                PromptSection(
                    title="Interpretation Order",
                    content=(
                        "1. First determine what each item expresses and assign a content_role.\n"
                        "2. Then decide what the stage as a whole is mainly expressing: planning, environment, execution, validation, reference, or constraint.\n"
                        "3. Only after semantic interpretation, decide whether to emit zero, one, or multiple steps.\n"
                        "4. Keep stage-level contexts only when they do not naturally belong to a single step.\n"
                        "5. Infer knowledge needs, defaulting to step-linked needs and using stage-wide needs only when shared across the stage.\n"
                        "6. If you emit knowledge_needs.step_refs, reference emitted steps by synthetic step ids in order, using the current stage id prefix derived from item_ids, such as ST-001-SP-001."
                    ),
                ),
                PromptSection(
                    title="Stage Semantics",
                    content=(
                        "Classify the current stage mentally as planning, environment, execution, validation, reference, or constraint before deciding step structure. "
                        "Do not force every stage into steps. "
                        "Planning, environment, and reference stages may validly produce zero steps. "
                        "Execution and validation stages usually should produce steps when the content expresses concrete operations or checks. "
                        "Constraint stages may produce zero steps unless the text defines an explicit gating action or verification action."
                    ),
                ),
                PromptSection(
                    title="Item Role Rules",
                    content=(
                        "Use content_role to classify each item before building the outline. "
                        "`input` means environment facts, current state, or given parameters. "
                        "`human_output` means a human-produced plan, design, mapping, or target result. "
                        "`system_output` means command output, execution result, or observed returned data. "
                        "`goal` means an intended target state or expected result. "
                        "`reference` means explanatory or lookup material. "
                        "`constraint` means compatibility limits, safety rules, or boundaries. "
                        "`action` means an operation or verification step description. "
                        "Use `other` only when none of the roles fit."
                    ),
                ),
                PromptSection(
                    title="Step Assembly",
                    content=(
                        "A step must represent one complete operation goal, configuration goal, verification goal, inspection goal, or cutover goal. "
                        "Do not split each command, config line, expected output line, or table row into separate steps. "
                        "Prefer grouping explanatory text, commands, config edits, expected outputs, and follow-up verification into one coherent step when they describe one operational unit."
                    ),
                ),
                PromptSection(
                    title="Domain Semantics",
                    content=(
                        "For infrastructure and database documents, preserve domain distinctions instead of collapsing nearby terms. "
                        "Treat topology, deployment, modeling, routing, compatibility, and capacity semantics as different meanings even when they appear in the same stage. "
                        "For SequoiaDB terminology, follow the bundled domain references as the source of truth instead of reinterpreting nearby terms from local context."
                    ),
                ),
                PromptSection(
                    title="Table Handling",
                    content=(
                        "For a table item, first infer what the table is describing from headers, row_count, repeated row patterns, and either full rows or sampled rows depending on table size. "
                        "A table may represent a planning result, an environment baseline, a configuration inventory, a validation basis, a glossary, a topology matrix, a parameter dictionary, a metadata model, or a reference mapping. "
                        "Do not decide step structure until that semantic role is clear. "
                        "Treat the table as one structured block, not as many standalone steps, unless it explicitly defines ordered operations. "
                        "Glossary tables, role tables, deployment-unit tables, parameter tables, and metadata-model tables are usually authoritative reference/context, not action steps."
                    ),
                ),
                PromptSection(
                    title="Code Block Handling",
                    content=(
                        "Treat a code_block item as executable content, command example, configuration example, or script evidence. "
                        "Attach it to a step when it operationally supports a nearby action or verification goal. "
                        "Only promote a code block to its own step when it independently expresses a complete operation goal. "
                        "Use the language and content_preview fields when distinguishing command snippets, config samples, and returned output."
                    ),
                ),
                PromptSection(
                    title="Command And Output Handling",
                    content=(
                        "Commands usually belong inside a step as the execution method, validation method, or evidence, not as standalone steps. "
                        "Expected return sections, especially content introduced as expected output or returned output, should usually become `expected_output` contexts. "
                        "When a command is followed by expected output, config changes, and re-check actions, prefer treating them as one continuous operational step."
                    ),
                ),
                PromptSection(
                    title="Grouping Hints",
                    content=(
                        "A paragraph, list item, table, and code block may describe one combined operational unit. "
                        "Prefer fewer coherent steps with supporting contexts over many fragmented steps."
                    ),
                ),
            ]
        )
        return self._builder.build(
            task=(
                "Extract a stable outline for the current stage. "
                "Use the provided item_ids directly in item_refs only. "
                "Do not invent item_ids. "
                "First classify each item with content_role, then organize the outline. "
                "A step should represent an executable, planning, or verifiable operations goal only when the stage semantics support it. "
                "Contexts should capture supporting information such as expected output, config items, references, and notes. "
                "Knowledge needs should primarily serve concrete steps. "
                "When step_refs are needed, use emitted synthetic step ids in step order for the current stage, such as ST-001-SP-001."
            ),
            context_sections=context_sections,
            output_schema=_STAGE_OUTLINE_OUTPUT_SCHEMA,
        )

    def _build_document_context_sections(self, *, doc_summary: str | None) -> list[PromptSection]:
        sections: list[PromptSection] = []
        if self._scenario_hint:
            sections.append(PromptSection(title="Scenario Hint", content=self._scenario_hint))
        if self._scenario_description:
            sections.append(PromptSection(title="Scenario Description", content=self._scenario_description))
        if doc_summary:
            sections.append(PromptSection(title="Document Summary", content=doc_summary))
        return sections


def build_outline_extraction_prompt_builder(
    *,
    domain_name: str | None = None,
    domain_concepts: str | None = None,
    scenario_hint: str | None = None,
    scenario_description: str | None = None,
    extra_system_sections: list[PromptSection] | None = None,
    extra_developer_sections: list[PromptSection] | None = None,
) -> OutlineExtractionPromptBuilder:
    system_sections = [
        PromptSection(
            title="Role",
            content=(
                "You extract operational outlines from infrastructure and database documents. "
                "Preserve structural meaning, avoid hallucinations, and prefer stable reusable labels."
            ),
        ),
        PromptSection(
            title="Boundary",
            content=(
                "Do not parse markdown structure from scratch. "
                "The stage boundary and item list are already given. "
                "Your job is semantic interpretation, role classification, and outline normalization only."
            ),
        ),
        PromptSection(
            title="Interpretation First",
            content=(
                "Do not force every stage into the same action-oriented shape. "
                "First determine what the content is expressing, then decide whether steps should exist and what role each item plays."
            ),
        ),
        PromptSection(
            title="Domain Instruction Priority",
            content=(
                "Treat the bundled SequoiaDB domain references as authoritative instructions for terminology and semantic disambiguation. "
                "When the current document uses nearby but different terms, preserve the distinctions defined by those references instead of collapsing them."
            ),
        ),
        PromptSection(
            title="Step Rules",
            content=(
                "A step must be an actionable, planning, or verifiable operational goal. "
                "Do not turn pure background description into a step. "
                "Do not flatten every table cell or config line into standalone steps. "
                "Do not flatten every command or expected output line into standalone steps. "
                "Prefer grouping adjacent paragraph, list, table, and code block items when they describe one operation. "
                "It is valid for a stage to have zero steps when the stage only communicates inputs, reference material, or constraints."
            ),
        ),
        PromptSection(
            title="Context Rules",
            content=(
                "Use contexts for expected output, config items, references, and notes that support execution. "
                "Preserve code blocks and tables as supporting evidence when they help explain a step or the whole stage."
            ),
        ),
        PromptSection(
            title="Database Domain Heuristics",
            content=(
                "Do not over-convert database glossary or architecture content into steps. "
                "Reference sections that define node roles, deployment units, parameters, topology options, metadata models, or storage patterns should usually stay as contexts unless the text explicitly instructs an operation, verification, or migration action. "
                "When a section mixes action text with authoritative domain definitions, keep the definitions as supporting contexts instead of flattening them into procedural steps."
            ),
        ),
        PromptSection(
            title="Knowledge Need Rules",
            content=(
                "Knowledge needs should default to concrete step dependencies. "
                "Only emit stage-wide needs when the need is clearly shared across the stage and cannot be naturally attached to a single step. "
                "step_refs must use emitted synthetic step ids such as ST-001-SP-001, not item_ids and not goal text."
            ),
        ),
    ]
    system_sections.extend(_load_default_domain_reference_sections())
    builder = PromptBuilder(
        system_sections=system_sections,
        developer_sections=[
            PromptSection(
                title="Contract",
                content=(
                    "Return strict JSON matching the schema. "
                    "Do not wrap JSON in markdown. "
                    "Do not emit commentary. "
                    "item_refs must reference existing item_ids from Stage Items JSON. "
                    "step_refs must reference emitted step ids in the form ST-001-SP-001, not item_ids and not goal text."
                ),
            ),
        ],
    )
    if domain_concepts:
        title = f"{domain_name or 'Domain'} Core Concepts"
        builder = builder.with_system_section(title, domain_concepts)
    for section in extra_system_sections or []:
        builder = builder.with_system_section(section.title, section.content)
    for section in extra_developer_sections or []:
        builder = builder.with_developer_section(section.title, section.content)
    return OutlineExtractionPromptBuilder(
        builder=builder,
        scenario_hint=scenario_hint,
        scenario_description=scenario_description,
    )


def _serialize_prompt_item(item: object) -> dict[str, Any]:
    item_id = getattr(item, "item_id", "")
    block_type = getattr(item, "block_type", "")
    content = getattr(item, "content", "")
    attrs = getattr(item, "attrs", {})

    payload: dict[str, Any] = {
        "item_id": item_id,
        "block_type": block_type,
    }

    if block_type == "table":
        headers = list(attrs.get("headers", []))
        rows = list(attrs.get("rows", []))
        payload["headers"] = headers
        payload["row_count"] = len(rows)
        if len(rows) <= TABLE_FULL_ROWS_THRESHOLD:
            payload["rows"] = rows
            payload["table_content_mode"] = "full_rows"
        else:
            payload["sample_rows"] = _sample_table_rows(rows)
            payload["table_content_mode"] = "sampled_rows"
        payload["repeated_pattern_hint"] = _table_pattern_hint(rows)
        payload["table_summary"] = _table_summary(headers, rows)
        return payload

    if block_type == "code_block":
        lines = str(content).splitlines()
        payload["language"] = attrs.get("language")
        payload["line_count"] = len(lines)
        payload["content_preview"] = "\n".join(lines[:8])
        return payload

    compact = str(content).strip()
    if compact:
        payload["content"] = compact
    if attrs:
        payload["attrs"] = attrs
    return payload


def _table_pattern_hint(rows: list[Any]) -> str:
    widths = sorted({len(row) for row in rows if isinstance(row, list)})
    if len(widths) == 1:
        return f"uniform_row_width={widths[0]}"
    return "mixed_row_width"


def _table_summary(headers: list[Any], rows: list[Any]) -> str:
    header_preview = ", ".join(str(header).strip() for header in headers[:6] if str(header).strip())
    first_cells: list[str] = []
    for row in rows[:5]:
        if not isinstance(row, list) or not row:
            continue
        cell = str(row[0]).strip()
        if cell:
            first_cells.append(cell)
    first_cell_preview = ", ".join(first_cells[:5])
    parts: list[str] = []
    if header_preview:
        parts.append(f"headers={header_preview}")
    if first_cell_preview:
        parts.append(f"first_column_examples={first_cell_preview}")
    return "; ".join(parts) if parts else "no_compact_summary"


def _sample_table_rows(rows: list[Any]) -> list[Any]:
    if len(rows) <= TABLE_FULL_ROWS_THRESHOLD:
        return rows[:]
    return rows[:3] + rows[-2:]


@lru_cache(maxsize=1)
def _load_default_domain_reference_sections() -> tuple[PromptSection, ...]:
    sections: list[PromptSection] = []
    for title, path in _DEFAULT_DOMAIN_REFERENCE_PATHS:
        try:
            content = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if content:
            sections.append(PromptSection(title=title, content=content))
    return tuple(sections)


__all__ = [
    "OUTLINE_CONTENT_ROLES",
    "OUTLINE_CONTEXT_TYPES",
    "OUTLINE_INFO_SOURCES",
    "OutlineExtractionPromptBuilder",
    "TABLE_FULL_ROWS_THRESHOLD",
    "build_outline_extraction_prompt_builder",
]
