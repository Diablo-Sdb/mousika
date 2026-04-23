from __future__ import annotations

import unittest

from mousika.document_compilation.outline_prompts import (
    OUTLINE_CONTEXT_TYPES,
    OUTLINE_INFO_SOURCES,
    build_outline_extraction_prompt_builder,
)
from mousika.llm import PromptBuilder, PromptSection


class FakeItem:
    def __init__(self, item_id: str, block_type: str, content: str, attrs: dict[str, object] | None = None) -> None:
        self.item_id = item_id
        self.block_type = block_type
        self.content = content
        self.attrs = attrs or {}


class PromptBuilderTestCase(unittest.TestCase):
    def test_build_renders_instructions_and_task_sections(self) -> None:
        builder = (
            PromptBuilder()
            .with_system_section("Role", "You normalize compilation units.")
            .with_developer_section("Contract", "Return strict JSON.")
        )

        spec = builder.build(
            task="Normalize the current heading.",
            context_sections=[PromptSection(title="Heading", content="heading")],
            output_schema={"type": "object"},
        )

        self.assertIn("## Role", spec.instructions or "")
        self.assertIn("You normalize compilation units.", spec.instructions or "")
        self.assertIn("## Contract", spec.instructions or "")
        self.assertIn("## Task", spec.prompt)
        self.assertIn("## Heading", spec.prompt)
        self.assertEqual(spec.output_schema, {"type": "object"})

    def test_build_outline_extraction_prompt_builder_includes_domain_concepts(self) -> None:
        builder = build_outline_extraction_prompt_builder(
            domain_name="SDB",
            domain_concepts="Catalog Coord Data are common cluster roles.",
            scenario_hint="capacity_expansion",
            scenario_description="Outline extraction for an expansion workflow.",
        )

        spec = builder.build_stage_outline_prompt(
            stage_summary="Precheck",
            doc_summary="SDB upgrade plan",
            items=[FakeItem("ST-001-IT-001", "paragraph", "Confirm compatibility.")],
        )

        self.assertIn("## Role", spec.instructions or "")
        self.assertIn("## Domain Instruction Priority", spec.instructions or "")
        self.assertIn("## 巨杉产品核心概念词典", spec.instructions or "")
        self.assertIn("## 巨杉生产系统概念介绍", spec.instructions or "")
        self.assertIn("业务域", spec.instructions or "")
        self.assertIn("## SDB Core Concepts", spec.instructions or "")
        self.assertIn("Catalog Coord Data", spec.instructions or "")
        self.assertIn("## Scenario Hint", spec.prompt)
        self.assertIn("capacity_expansion", spec.prompt)
        self.assertIn("## Scenario Description", spec.prompt)
        self.assertIn("## Stage Heading", spec.prompt)
        self.assertIn("## Stage Items JSON", spec.prompt)
        self.assertIn("## Stage Semantics", spec.prompt)
        self.assertIn("planning, environment, execution, validation, reference, or constraint", spec.prompt)
        self.assertIn("## Domain Semantics", spec.prompt)
        self.assertIn("bundled domain references as the source of truth", spec.prompt)
        self.assertEqual(
            spec.output_schema["required"],
            ["stage_name", "stage_contexts", "steps", "knowledge_needs"],
        )

    def test_default_builder_loads_bundled_sequoia_domain_references(self) -> None:
        builder = build_outline_extraction_prompt_builder()

        spec = builder.build_stage_outline_prompt(
            stage_summary="Capacity",
            items=[FakeItem("ST-001-IT-001", "paragraph", "Analyze current capacity.")],
        )

        self.assertIn("## 巨杉产品核心概念词典", spec.instructions or "")
        self.assertIn("## 巨杉生产系统概念介绍", spec.instructions or "")
        self.assertIn("巨杉数据库", spec.instructions or "")
        self.assertIn("业务域", spec.instructions or "")

    def test_stage_outline_prompt_uses_controlled_enums(self) -> None:
        builder = build_outline_extraction_prompt_builder()

        spec = builder.build_stage_outline_prompt(
            stage_summary="Configuration",
            items=[
                FakeItem("ST-001-IT-001", "paragraph", "Edit sysctl config."),
                FakeItem(
                    "ST-001-IT-003",
                    "table",
                    "",
                    {"headers": ["key", "value"], "rows": [["role", "catalog"], ["mode", "primary"]]},
                ),
                FakeItem("ST-001-IT-002", "code_block", "vm.swappiness = 0", {"language": "bash"}),
            ],
        )

        step_source_schema = spec.output_schema["properties"]["steps"]["items"]["properties"]["info"]["items"]["properties"]["source"]
        context_type_schema = spec.output_schema["properties"]["stage_contexts"]["items"]["properties"]["context_type"]
        self.assertEqual(step_source_schema["enum"], list(OUTLINE_INFO_SOURCES))
        self.assertEqual(context_type_schema["enum"], list(OUTLINE_CONTEXT_TYPES))
        self.assertIn("ST-001-IT-001", spec.prompt)
        self.assertIn("code_block", spec.prompt)
        self.assertIn('"row_count": 2', spec.prompt)
        self.assertIn('"rows"', spec.prompt)
        self.assertIn('"table_content_mode": "full_rows"', spec.prompt)
        self.assertNotIn('"sample_rows"', spec.prompt)
        self.assertIn('"repeated_pattern_hint": "uniform_row_width=2"', spec.prompt)
        self.assertIn('"table_summary"', spec.prompt)
        self.assertIn("## Table Handling", spec.prompt)
        self.assertIn("## Code Block Handling", spec.prompt)
        self.assertIn("## Step Assembly", spec.prompt)
        self.assertIn("## Command And Output Handling", spec.prompt)
        self.assertIn("## Fact Reference Rules", spec.prompt)
        self.assertIn('"language": "bash"', spec.prompt)
        self.assertIn("## Item Role Rules", spec.prompt)
        self.assertIn("First determine what each item is expressing", spec.prompt)
        self.assertIn("For a table item, first infer what the table is describing", spec.prompt)
        self.assertIn("Treat a code_block item as executable content", spec.prompt)
        self.assertIn("Commands usually belong inside a step", spec.prompt)
        self.assertIn("Expected return sections", spec.prompt)
        self.assertIn("reuse exact fact names already declared in step `info.name`", spec.prompt)
        self.assertIn("Do not invent a new fact name", spec.prompt)
        self.assertIn("Keep the same name across `info.name` and `required_facts`", spec.prompt)
        self.assertIn("step_refs must use emitted synthetic step ids", spec.instructions or "")
        self.assertIn("ST-001-SP-001", spec.prompt)

    def test_large_table_serialization_uses_sampling(self) -> None:
        builder = build_outline_extraction_prompt_builder()

        spec = builder.build_stage_outline_prompt(
            stage_summary="Glossary",
            items=[
                FakeItem(
                    "ST-001-IT-001",
                    "table",
                    "",
                    {
                        "headers": ["term", "meaning"],
                        "rows": [
                            ["coord", "router node"],
                            ["catalog", "metadata node"],
                            ["data", "data node"],
                            ["domain", "replica-group scope"],
                            ["LSN", "replication progress"],
                            ["weight", "election weight"],
                            ["replsize", "write quorum"],
                            ["group id", "replica group id"],
                            ["node id", "node id"],
                        ],
                    },
                )
            ],
        )

        self.assertIn('"sample_rows"', spec.prompt)
        self.assertIn('"table_content_mode": "sampled_rows"', spec.prompt)
        self.assertNotIn('"rows"', spec.prompt)
        self.assertIn("domain, LSN", spec.prompt)
        self.assertIn('"node id"', spec.prompt)
        self.assertIn('first_column_examples=coord, catalog, data, domain, LSN', spec.prompt)


if __name__ == "__main__":
    unittest.main()
