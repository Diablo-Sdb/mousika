import unittest

from mousika.document_compilation import (
    DocumentOutline,
    FactField,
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


class FakeStructuredErrorProvider:
    def __init__(self, *, structured_output: object = None, structured_output_error: str | None = None) -> None:
        self._structured_output = structured_output
        self._structured_output_error = structured_output_error

    def generate(self, request: LLMGenerateRequest) -> LLMGenerationResult:
        return LLMGenerationResult(
            structured_output=self._structured_output,
            structured_output_error=self._structured_output_error,
        )

    def close(self) -> None:
        return None


class FakeStructuredSequenceProvider:
    def __init__(self, outputs: list[LLMGenerationResult]) -> None:
        self._outputs = list(outputs)
        self.requests: list[LLMGenerateRequest] = []

    def generate(self, request: LLMGenerateRequest) -> LLMGenerationResult:
        self.requests.append(request)
        if not self._outputs:
            return LLMGenerationResult(structured_output={})
        return self._outputs.pop(0)

    def close(self) -> None:
        return None


class OutlineExtractionTestCase(unittest.TestCase):
    def test_extract_outline_artifacts_groups_nodes_by_h2_stage(self) -> None:
        markdown = """## Precheck
Confirm version compatibility.
- Check cluster node health.
## Rollback
Prepare rollback package.
"""
        doc_tree = build_doc_tree(
            doc_id="doc-1",
            doc_name="deploy-plan.md",
            markdown=markdown,
        )

        artifacts = extract_outline_artifacts(doc_tree)

        self.assertEqual(len(artifacts.stage_candidates), 2)
        self.assertEqual(artifacts.stage_candidates[0].heading_text, "Precheck")
        self.assertEqual(artifacts.stage_candidates[1].heading_text, "Rollback")

    def test_extract_outline_artifacts_stops_stage_at_h1_boundary(self) -> None:
        markdown = """# Background
## Requirement
Scope table follows.

# Plan
## Overview
Plan starts here.
"""
        doc_tree = build_doc_tree(
            doc_id="doc-h1-boundary",
            doc_name="deploy-plan.md",
            markdown=markdown,
        )

        artifacts = extract_outline_artifacts(doc_tree)

        self.assertEqual(len(artifacts.stage_candidates), 2)
        self.assertEqual(artifacts.stage_candidates[0].heading_text, "Requirement")
        self.assertEqual(len(artifacts.stage_candidates[0].nodes), 1)
        self.assertEqual(artifacts.stage_candidates[0].nodes[0].node_type.value, "paragraph")
        self.assertEqual(artifacts.stage_candidates[1].heading_text, "Overview")

    def test_build_document_outline_requires_normalizer(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-2",
            doc_name="deploy-plan.md",
            markdown="## Precheck\nConfirm version compatibility.\n",
        )

        with self.assertRaisesRegex(ValueError, "requires an LLM normalizer"):
            build_document_outline(doc_tree)

    def test_build_document_outline_returns_nested_stage_structure(self) -> None:
        markdown = """## Precheck
Confirm version compatibility.

```bash
check-version.sh
```
"""
        doc_tree = build_doc_tree(
            doc_id="doc-3",
            doc_name="deploy-plan.md",
            summary="Upgrade plan",
            markdown=markdown,
        )
        provider = FakeStructuredProvider(
            [
                {
                    "stage_name": "precheck",
                    "stage_contexts": [],
                    "steps": [
                        {
                            "goal": "Confirm version compatibility.",
                            "item_refs": ["ST-001-IT-001"],
                            "info": [],
                            "contexts": [
                                {
                                    "context_type": "reference",
                                    "content": "check-version.sh",
                                    "item_refs": ["ST-001-IT-002"],
                                }
                            ],
                        }
                    ],
                    "knowledge_needs": [
                        {
                            "intent": "version_compatibility",
                            "subject": "current_to_target_version",
                            "required_facts": ["current_version", "target_version"],
                            "step_refs": ["ST-001-SP-001"],
                            "item_refs": [],
                        }
                    ],
                }
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertIsInstance(outline, DocumentOutline)
        self.assertEqual(outline.doc_id, "doc-3")
        self.assertEqual(len(outline.stages), 1)
        stage = outline.stages[0]
        self.assertEqual(stage.stage_id, "ST-001")
        self.assertEqual(stage.stage_name, "precheck")
        self.assertEqual(stage.summary, "Precheck")
        self.assertEqual(len(stage.items), 2)
        self.assertEqual(stage.items[0].block_type, "paragraph")
        self.assertEqual(stage.items[1].block_type, "code_block")
        self.assertEqual(len(stage.steps), 1)
        self.assertEqual(stage.steps[0].step_id, "ST-001-SP-001")
        self.assertEqual(stage.steps[0].goal, "Confirm version compatibility.")
        self.assertEqual(stage.steps[0].item_refs, ["ST-001-IT-001"])
        self.assertEqual(
            [(context.context_type, context.content) for context in stage.steps[0].contexts],
            [("reference", "check-version.sh")],
        )
        self.assertEqual(len(stage.knowledge_needs), 1)
        self.assertEqual(stage.knowledge_needs[0].step_refs, ["ST-001-SP-001"])
        self.assertEqual(stage.knowledge_needs[0].intent, "version_compatibility")
        self.assertEqual(stage.knowledge_needs[0].required_facts, ["F-001", "F-002"])
        self.assertEqual(
            [
                (fact.fact_id, fact.name, fact.source, fact.declared_by_steps, fact.required_by_needs)
                for fact in outline.fact_fields
            ],
            [
                (
                    "F-001",
                    "current_version",
                    "unknown",
                    [],
                    ["ST-001-KN-001"],
                ),
                (
                    "F-002",
                    "target_version",
                    "unknown",
                    [],
                    ["ST-001-KN-001"],
                ),
            ],
        )
        self.assertEqual(len(provider.requests), 1)

    def test_build_document_outline_keeps_stage_level_contexts(self) -> None:
        markdown = """## Precheck
Confirm version compatibility.

| key | value |
| --- | --- |
| role | catalog |
"""
        doc_tree = build_doc_tree(
            doc_id="doc-stage-context",
            doc_name="deploy-plan.md",
            markdown=markdown,
        )
        provider = FakeStructuredProvider(
            [
                {
                    "stage_name": "precheck",
                    "stage_contexts": [
                        {
                            "context_type": "reference",
                            "content": "role | catalog",
                            "item_refs": ["ST-001-IT-002"],
                        }
                    ],
                    "steps": [
                        {
                            "goal": "Confirm version compatibility.",
                            "item_refs": ["ST-001-IT-001"],
                            "info": [],
                            "contexts": [],
                        }
                    ],
                    "knowledge_needs": [],
                }
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        stage = outline.stages[0]
        self.assertEqual(len(stage.contexts), 1)
        self.assertEqual(stage.contexts[0].context_type, "reference")
        self.assertEqual(stage.contexts[0].item_refs, ["ST-001-IT-002"])
        self.assertEqual(len(stage.steps), 1)

    def test_build_document_outlines_preserves_document_isolation(self) -> None:
        doc_tree_1 = build_doc_tree(
            doc_id="doc-a",
            doc_name="a.md",
            markdown="## Stage A\nStep A\n",
        )
        doc_tree_2 = build_doc_tree(
            doc_id="doc-b",
            doc_name="b.md",
            markdown="## Stage B\nStep B\n",
        )
        provider = FakeStructuredProvider(
            [
                {
                    "stage_name": "stage_a",
                    "stage_contexts": [],
                    "steps": [{"goal": "Step A", "item_refs": ["ST-001-IT-001"], "info": [], "contexts": []}],
                    "knowledge_needs": [],
                },
                {
                    "stage_name": "stage_b",
                    "stage_contexts": [],
                    "steps": [{"goal": "Step B", "item_refs": ["ST-001-IT-001"], "info": [], "contexts": []}],
                    "knowledge_needs": [],
                },
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outlines = build_document_outlines([doc_tree_1, doc_tree_2], normalizer=normalizer)

        self.assertEqual([outline.doc_id for outline in outlines], ["doc-a", "doc-b"])
        self.assertEqual(outlines[0].stages[0].steps[0].goal, "Step A")
        self.assertEqual(outlines[1].stages[0].steps[0].goal, "Step B")

    def test_build_document_outline_builds_generic_fact_schema_from_steps_and_needs(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-facts",
            doc_name="deploy-plan.md",
            markdown="## Precheck\nConfirm version compatibility.\n",
        )
        provider = FakeStructuredProvider(
            [
                {
                    "stage_name": "precheck",
                    "stage_contexts": [],
                    "steps": [
                        {
                            "goal": "Confirm version compatibility.",
                            "item_refs": ["ST-001-IT-001"],
                            "info": [
                                {"name": "current_version", "source": "input"},
                                {"name": "target_version", "source": "input"},
                                {"name": "deployment_mode", "source": "derived"},
                            ],
                            "contexts": [],
                        }
                    ],
                    "knowledge_needs": [
                        {
                            "intent": "version_compatibility",
                            "subject": "current_to_target_version",
                            "required_facts": [
                                "current_version",
                                "target_version",
                                "compatibility_matrix_version",
                            ],
                            "step_refs": ["ST-001-SP-001"],
                            "item_refs": [],
                        }
                    ],
                }
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertEqual(outline.stages[0].knowledge_needs[0].required_facts, ["F-001", "F-002", "F-004"])
        self.assertEqual(
            outline.fact_fields,
            [
                FactField(
                    fact_id="F-001",
                    name="current_version",
                    source="input",
                    declared_by_steps=["ST-001-SP-001"],
                    required_by_needs=["ST-001-KN-001"],
                ),
                FactField(
                    fact_id="F-002",
                    name="target_version",
                    source="input",
                    declared_by_steps=["ST-001-SP-001"],
                    required_by_needs=["ST-001-KN-001"],
                ),
                FactField(
                    fact_id="F-003",
                    name="deployment_mode",
                    source="derived",
                    declared_by_steps=["ST-001-SP-001"],
                    required_by_needs=[],
                ),
                FactField(
                    fact_id="F-004",
                    name="compatibility_matrix_version",
                    source="unknown",
                    declared_by_steps=[],
                    required_by_needs=["ST-001-KN-001"],
                ),
            ],
        )

    def test_build_document_outline_marks_fact_source_as_mixed_when_declared_multiple_ways(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-facts-mixed",
            doc_name="deploy-plan.md",
            markdown="## Precheck\nConfirm version compatibility.\n",
        )
        provider = FakeStructuredProvider(
            [
                {
                    "stage_name": "precheck",
                    "stage_contexts": [],
                    "steps": [
                        {
                            "goal": "Collect facts.",
                            "item_refs": ["ST-001-IT-001"],
                            "info": [
                                {"name": "deployment_mode", "source": "input"},
                                {"name": "deployment_mode", "source": "derived"},
                            ],
                            "contexts": [],
                        }
                    ],
                    "knowledge_needs": [],
                }
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertEqual(len(outline.fact_fields), 1)
        self.assertEqual(outline.fact_fields[0].name, "deployment_mode")
        self.assertEqual(outline.fact_fields[0].source, "mixed")

    def test_build_document_outline_resolves_required_facts_by_fact_id(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-fact-ids",
            doc_name="deploy-plan.md",
            markdown="## Precheck\nConfirm version compatibility.\n",
        )
        provider = FakeStructuredProvider(
            [
                {
                    "stage_name": "precheck",
                    "stage_contexts": [],
                    "steps": [
                        {
                            "goal": "Collect facts.",
                            "item_refs": ["ST-001-IT-001"],
                            "info": [
                                {"name": "current_version", "source": "input"},
                                {"name": "target_version", "source": "input"},
                            ],
                            "contexts": [],
                        }
                    ],
                    "knowledge_needs": [
                        {
                            "intent": "version_compatibility",
                            "subject": "current_to_target_version",
                            "required_facts": ["F-001", "F-002"],
                            "step_refs": ["ST-001-SP-001"],
                            "item_refs": [],
                        }
                    ],
                }
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertEqual(
            [(fact.fact_id, fact.name, fact.required_by_needs) for fact in outline.fact_fields],
            [
                ("F-001", "current_version", ["ST-001-KN-001"]),
                ("F-002", "target_version", ["ST-001-KN-001"]),
            ],
        )

    def test_build_document_outline_ignores_unstable_required_fact_descriptions(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-fact-descriptions",
            doc_name="deploy-plan.md",
            markdown="## Precheck\nConfirm version compatibility.\n",
        )
        provider = FakeStructuredProvider(
            [
                {
                    "stage_name": "precheck",
                    "stage_contexts": [],
                    "steps": [
                        {
                            "goal": "Collect facts.",
                            "item_refs": ["ST-001-IT-001"],
                            "info": [{"name": "current_version", "source": "input"}],
                            "contexts": [],
                        }
                    ],
                    "knowledge_needs": [
                        {
                            "intent": "version_compatibility",
                            "subject": "current_to_target_version",
                            "required_facts": [
                                "current_version",
                                "the current version running in production",
                                "F-999",
                            ],
                            "step_refs": ["ST-001-SP-001"],
                            "item_refs": [],
                        }
                    ],
                }
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertEqual(
            outline.stages[0].knowledge_needs[0].required_facts,
            ["F-001"],
        )
        self.assertEqual(
            outline.fact_fields,
            [
                FactField(
                    fact_id="F-001",
                    name="current_version",
                    source="input",
                    declared_by_steps=["ST-001-SP-001"],
                    required_by_needs=["ST-001-KN-001"],
                )
            ],
        )

    def test_build_document_outline_rejects_missing_structured_stage_output(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-invalid",
            doc_name="deploy-plan.md",
            markdown="## Precheck\nConfirm version compatibility.\n",
        )
        provider = FakeStructuredProvider([{}])
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        with self.assertRaisesRegex(
            ValueError,
            r"did not return valid structured stage outline output: stage=ST-001 \(Precheck\); validation_error=missing required keys:",
        ):
            build_document_outline(doc_tree, normalizer=normalizer)

    def test_build_document_outline_reports_structured_parse_error_details(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-parse-error",
            doc_name="deploy-plan.md",
            markdown="## Precheck\nConfirm version compatibility.\n",
        )
        provider = FakeStructuredErrorProvider(
            structured_output=None,
            structured_output_error="Invalid JSON: unexpected trailing text",
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        with self.assertRaisesRegex(
            ValueError,
            r"stage=ST-001 \(Precheck\); parse_error=Invalid JSON: unexpected trailing text; validation_error=expected dict payload, got NoneType",
        ):
            build_document_outline(doc_tree, normalizer=normalizer)

    def test_build_document_outline_retries_empty_structured_stage_output(self) -> None:
        doc_tree = build_doc_tree(
            doc_id="doc-retry",
            doc_name="deploy-plan.md",
            markdown="## Precheck\nConfirm version compatibility.\n",
        )
        provider = FakeStructuredSequenceProvider(
            [
                LLMGenerationResult(
                    structured_output=None,
                    structured_output_error="Structured output requested but model returned empty text.",
                ),
                LLMGenerationResult(
                    structured_output={
                        "stage_name": "precheck",
                        "stage_contexts": [],
                        "steps": [{"goal": "Confirm version compatibility.", "item_refs": ["ST-001-IT-001"], "info": [], "contexts": []}],
                        "knowledge_needs": [],
                    }
                ),
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertEqual(outline.stages[0].stage_name, "precheck")
        self.assertEqual(len(provider.requests), 2)


if __name__ == "__main__":
    unittest.main()
