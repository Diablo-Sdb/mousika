from __future__ import annotations

import unittest

from mousika.document_compilation.outline_prompts import (
    OUTLINE_INFO_SOURCES,
    build_outline_extraction_prompt_builder,
)
from mousika.llm import PromptBuilder, PromptSection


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

        spec = builder.build_stage_name_prompt(heading_text="部署前检查", doc_summary="SDB 升级方案")

        self.assertIn("## 大纲提取角色", spec.instructions or "")
        self.assertIn("## SDB Core Concepts", spec.instructions or "")
        self.assertIn("Catalog Coord Data", spec.instructions or "")
        self.assertIn("## Scenario Hint", spec.prompt)
        self.assertIn("capacity_expansion", spec.prompt)
        self.assertIn("## Scenario Description", spec.prompt)
        self.assertIn("## Heading", spec.prompt)
        self.assertEqual(spec.output_schema["required"], ["stage_name"])

    def test_step_prompt_uses_controlled_info_source_enum(self) -> None:
        builder = build_outline_extraction_prompt_builder()

        spec = builder.build_step_goal_prompt(
            stage_heading_text="升级前检查",
            step_text="确认当前版本是否支持直接升级到目标版本。",
            sibling_texts=["检查节点状态"],
        )

        source_schema = spec.output_schema["properties"]["info"]["items"]["properties"]["source"]
        self.assertEqual(source_schema["enum"], list(OUTLINE_INFO_SOURCES))
        self.assertIn("## Sibling Step Candidates", spec.prompt)

    def test_knowledge_need_prompt_uses_open_intent_rule(self) -> None:
        builder = build_outline_extraction_prompt_builder()

        spec = builder.build_knowledge_need_prompt(
            step_goal="确认当前版本与目标版本是否兼容",
            step_info_names=["current_version", "target_version"],
        )

        intent_schema = spec.output_schema["properties"]["intent"]
        self.assertEqual(intent_schema, {"type": "string"})
        self.assertIn("## Known Info Names", spec.prompt)
        self.assertIn("knowledge intent 使用英文 snake_case", spec.instructions or "")
        self.assertIn("## 开放式 knowledge intent 示例", spec.instructions or "")


if __name__ == "__main__":
    unittest.main()
