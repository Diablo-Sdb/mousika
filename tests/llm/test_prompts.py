import unittest

from mousika.document_compilation.outline_prompts import (
    OutlineExtractionPromptBuilder,
    build_outline_extraction_prompt_builder,
)


class OutlinePromptBuilderTestCase(unittest.TestCase):
    def test_build_outline_extraction_prompt_builder_includes_domain_concepts(self) -> None:
        builder = build_outline_extraction_prompt_builder(
            scenario_hint="expansion",
            domain_name="SDB",
            domain_concepts="Catalog Coord Data are common cluster roles.",
        )

        spec = builder.build_document_outline_prompt(
            doc_summary="Expansion plan",
            serialized_section_candidates=[
                {"section_id": "SEC-001", "title": "Overview", "heading_node_id": "heading-1", "items": []}
            ],
        )

        self.assertIn("## SDB Core Concepts", spec.instructions or "")
        self.assertIn("Catalog Coord Data", spec.instructions or "")

    def test_document_outline_prompt_uses_minimal_schema(self) -> None:
        builder = build_outline_extraction_prompt_builder()

        spec = builder.build_document_outline_prompt(
            doc_summary="Expansion plan",
            serialized_section_candidates=[
                {"section_id": "SEC-001", "title": "Overview", "heading_node_id": "heading-1", "items": []}
            ],
        )

        self.assertEqual(spec.output_schema["required"], ["sections"])
        section_schema = spec.output_schema["properties"]["sections"]["items"]
        self.assertIn("purpose", section_schema["properties"])
        self.assertIn("requirements", section_schema["properties"])
        self.assertIn("deliverables", section_schema["properties"])

    def test_document_outline_prompt_emphasizes_deliverable_gate(self) -> None:
        builder = OutlineExtractionPromptBuilder(
            scenario_hint="expansion",
            scenario_description="SequoiaDB expansion implementation document.",
        )

        spec = builder.build_document_outline_prompt(
            doc_summary="Expansion plan",
            serialized_section_candidates=[
                {"section_id": "SEC-001", "title": "Overview", "heading_node_id": "heading-1", "items": []}
            ],
        )

        self.assertIn("independently complete a task or sub-task", spec.instructions or "")
        self.assertIn("Do not emit statuses, runtime states, verification results, execution outcomes", spec.prompt)
