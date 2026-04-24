import unittest

from mousika.document_compilation import (
    DocumentOutline,
    LLMOutlineNormalizer,
    build_doc_tree,
    build_document_outline,
    build_document_outlines,
    extract_outline_artifacts,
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


class OutlineExtractionTestCase(unittest.TestCase):
    def test_extract_outline_artifacts_groups_nodes_by_h2_stage(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-1",
            doc_name="plan.md",
            markdown="## Background\nCurrent state\n## Verification\nRun checks\n",
        )

        artifacts = extract_outline_artifacts(doc_tree)

        self.assertEqual(len(artifacts.section_candidates), 2)
        self.assertEqual(artifacts.section_candidates[0].heading_text, "Background")
        self.assertEqual(artifacts.section_candidates[1].heading_text, "Verification")

    def test_build_document_outline_requires_normalizer(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-2",
            doc_name="plan.md",
            markdown="## Precheck\nConfirm version compatibility.\n",
        )

        with self.assertRaisesRegex(ValueError, "requires an LLM normalizer"):
            build_document_outline(doc_tree)

    def test_build_document_outline_returns_section_structure(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-3",
            doc_name="plan.md",
            summary="Expansion plan",
            markdown="## Preparation\nConfirm target host.\n\n```bash\nhostnamectl\n```\n",
        )
        provider = FakeStructuredProvider(
            [
                {
                    "sections": [
                        {
                            "section_id": "SEC-001",
                            "purpose": "Confirm the host baseline before deployment.",
                            "requirements": [
                                {
                                    "description": "Target host name or address.",
                                }
                            ],
                            "deliverables": [
                                {
                                    "description": "Host baseline confirmation script.",
                                }
                            ],
                        }
                    ]
                }
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertIsInstance(outline, DocumentOutline)
        self.assertEqual(outline.doc_id, "doc-3")
        self.assertEqual([(section.section_id, section.title) for section in outline.section_overview], [("SEC-001", "Preparation")])
        self.assertEqual(len(outline.sections), 1)
        section = outline.sections[0]
        self.assertEqual(section.purpose, "Confirm the host baseline before deployment.")
        self.assertEqual(len(section.items), 2)
        self.assertEqual(
            [(item.requirement_id, item.description) for item in section.requirements],
            [("SEC-001-REQ-001", "Target host name or address.")],
        )
        self.assertEqual(
            [(item.deliverable_id, item.description) for item in section.deliverables],
            [("SEC-001-DEL-001", "Host baseline confirmation script.")],
        )

    def test_build_document_outlines_preserves_document_isolation(self) -> None:
        doc_tree_1 = build_doc_tree(doc_id="doc-a", doc_name="a.md", markdown="## Overview\nA\n")
        doc_tree_2 = build_doc_tree(doc_id="doc-b", doc_name="b.md", markdown="## Overview\nB\n")
        provider = FakeStructuredProvider(
            [
                {"sections": [{"section_id": "SEC-001", "purpose": "A", "requirements": [], "deliverables": []}]},
                {"sections": [{"section_id": "SEC-001", "purpose": "B", "requirements": [], "deliverables": []}]},
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outlines = build_document_outlines([doc_tree_1, doc_tree_2], normalizer=normalizer)

        self.assertEqual([outline.doc_id for outline in outlines], ["doc-a", "doc-b"])
        self.assertEqual(outlines[0].sections[0].purpose, "A")
        self.assertEqual(outlines[1].sections[0].purpose, "B")

    def test_build_document_outline_matches_sections_by_section_id(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-4",
            doc_name="plan.md",
            markdown="## Preparation\nPrepare host.\n## Verification\nCheck result.\n",
        )
        provider = FakeStructuredProvider(
            [
                {
                    "sections": [
                        {"section_id": "SEC-002", "purpose": "Verify the change.", "requirements": [], "deliverables": []},
                        {"section_id": "SEC-001", "purpose": "Prepare the host.", "requirements": [], "deliverables": []},
                    ]
                }
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertEqual([(section.section_id, section.purpose) for section in outline.sections], [
            ("SEC-001", "Prepare the host."),
            ("SEC-002", "Verify the change."),
        ])
        self.assertEqual([(section.section_id, section.title) for section in outline.sections], [
            ("SEC-001", "Preparation"),
            ("SEC-002", "Verification"),
        ])
