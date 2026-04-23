import unittest

from mousika.document_compilation.doc_tree import build_doc_tree
from mousika.document_compilation.skill_pack import (
    DocumentTemplate,
    LLMSkillPackDocumentNormalizer,
    SkillPackPromptBuilder,
    TemplateDeliverable,
    TemplateRequirement,
    build_document_template,
    extract_section_candidates,
)
from mousika.llm import LLMClient, LLMGenerateRequest, LLMGenerationResult


class FakeStructuredProvider:
    def __init__(self, outputs: list[dict[str, object]]) -> None:
        self._outputs = list(outputs)
        self.requests: list[LLMGenerateRequest] = []

    def generate(self, request: LLMGenerateRequest) -> LLMGenerationResult:
        self.requests.append(request)
        if not self._outputs:
            return LLMGenerationResult(structured_output={})
        return LLMGenerationResult(structured_output=self._outputs.pop(0))

    def close(self) -> None:
        return None


class SkillPackTestCase(unittest.TestCase):
    def test_extract_section_candidates_groups_nodes_by_h2(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-1",
            doc_name="plan.md",
            markdown="## Background\nCurrent state\n## Verification\nRun checks\n",
        )

        candidates = extract_section_candidates(doc_tree)

        self.assertEqual(len(candidates), 2)
        self.assertEqual(candidates[0].heading_text, "Background")
        self.assertEqual(candidates[1].heading_text, "Verification")

    def test_build_document_template_extracts_sections_requirements_purposes_deliverables(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-2",
            doc_name="plan.md",
            summary="Expansion plan",
            markdown="## Preparation\nConfirm target host.\n\n```bash\nhostnamectl\n```\n",
        )
        provider = FakeStructuredProvider(
            [
                {
                    "sections": [
                        {
                            "title": "Preparation",
                            "purpose": "Confirm the host baseline before deployment.",
                            "item_refs": ["SEC-001-IT-001", "SEC-001-IT-002"],
                            "requirements": [
                                {
                                    "name": "target_host",
                                    "description": "Target host name or address.",
                                    "required": True,
                                    "item_refs": ["SEC-001-IT-001"],
                                }
                            ],
                            "deliverables": [
                                {
                                    "name": "prepared_host_check",
                                    "description": "Host baseline confirmation result.",
                                    "item_refs": ["SEC-001-IT-002"],
                                }
                            ],
                        }
                    ]
                }
            ]
        )
        normalizer = LLMSkillPackDocumentNormalizer(client=LLMClient(provider=provider))

        template = build_document_template(doc_tree, normalizer=normalizer)

        self.assertIsInstance(template, DocumentTemplate)
        self.assertEqual(template.doc_id, "doc-2")
        self.assertEqual(len(template.sections), 1)
        self.assertEqual(template.sections[0].purpose, "Confirm the host baseline before deployment.")
        self.assertEqual(len(template.sections[0].items), 2)
        self.assertEqual(
            [(item.requirement_id, item.name, item.required, item.section_refs) for item in template.sections[0].requirements],
            [("SEC-001-REQ-001", "target_host", True, ["SEC-001"])],
        )
        self.assertEqual(
            [(item.deliverable_id, item.name, item.section_refs) for item in template.sections[0].deliverables],
            [("SEC-001-DEL-001", "prepared_host_check", ["SEC-001"])],
        )
        self.assertEqual(
            [(section.section_id, section.title) for section in template.section_overview],
            [("SEC-001", "Preparation")],
        )
        self.assertEqual(len(provider.requests), 1)

    def test_document_template_builds_section_overview(self) -> None:
        template = DocumentTemplate(
            doc_id="doc-3",
            section_overview=[
                type("Overview", (), {"section_id": "SEC-001", "title": "Overview"})(),
            ],
            sections=[
                type("Section", (), {"section_id": "SEC-001", "title": "Overview"})(),
            ],
        )

        self.assertEqual([(section.section_id, section.title) for section in template.section_overview], [("SEC-001", "Overview")])


class SkillPackPromptBuilderTestCase(unittest.TestCase):
    def test_prompt_builder_can_build_document_prompt(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-prompt",
            doc_name="plan.md",
            markdown="## Preparation\nConfirm target host information.\n",
        )
        builder = SkillPackPromptBuilder(
            scenario_hint="expansion",
            scenario_description="SequoiaDB expansion implementation document.",
        )

        spec = builder.build_document_prompt(
            doc_summary=doc_tree.summary,
            serialized_section_candidates=[
                {
                    "section_id": "SEC-001",
                    "title": "Preparation",
                    "heading_node_id": "heading-1",
                    "items": [],
                }
            ],
        )

        self.assertIn("## Document Structure JSON", spec.prompt)
        self.assertIn("SEC-001", spec.prompt)
        self.assertEqual(spec.output_schema["required"], ["sections"])

    def test_prompt_builder_includes_bundled_domain_references_in_instructions(self) -> None:
        builder = SkillPackPromptBuilder(
            scenario_hint="expansion",
            domain_name="SDB",
            domain_concepts="Catalog Coord Data are common cluster roles.",
        )
        doc_tree = build_doc_tree(
            doc_id="doc-ref",
            doc_name="plan.md",
            summary="Expansion plan",
            markdown="## SequoiaDB deployment\nRun deployment.\n",
        )

        spec = builder.build_document_prompt(
            doc_summary=doc_tree.summary,
            serialized_section_candidates=[
                {
                    "section_id": "SEC-001",
                    "title": "SequoiaDB deployment",
                    "heading_node_id": "heading-1",
                    "items": [],
                }
            ],
        )

        self.assertIn("## Domain Instruction Priority", spec.instructions or "")
        self.assertIn("## SDB Core Concepts", spec.instructions or "")
        self.assertIn("Catalog Coord Data", spec.instructions or "")
        self.assertNotIn("## SDB Core Concepts", spec.prompt)

    def test_prompt_builder_emphasizes_deliverable_gate(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-rtg",
            doc_name="plan.md",
            markdown="## Overview\nAdd new groups.\n",
        )
        builder = SkillPackPromptBuilder(
            scenario_hint="expansion",
            scenario_description="SequoiaDB expansion implementation document.",
        )

        spec = builder.build_document_prompt(
            doc_summary=doc_tree.summary,
            serialized_section_candidates=[
                {
                    "section_id": "SEC-001",
                    "title": "Overview",
                    "heading_node_id": "heading-1",
                    "items": [],
                }
            ],
        )

        self.assertIn("identify its requirements, purpose, and deliverables", spec.prompt)
        self.assertIn("If quoting or showing the requirements alone would already satisfy the section purpose", spec.prompt)
        self.assertIn("Do not treat simple descriptions, summaries, or displays of requirements as deliverables", spec.prompt)
        self.assertIn("A valid deliverable must be able to independently complete a task or sub-task", spec.instructions or "")
        self.assertIn("Do not emit statuses, runtime states, verification results, execution outcomes", spec.prompt)


if __name__ == "__main__":
    unittest.main()
