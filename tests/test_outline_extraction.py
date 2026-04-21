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
        markdown = """## 部署前检查
确认版本兼容性。
- 检查集群节点状态
## 回滚方案
准备回滚包。"""
        doc_tree = build_doc_tree(
            doc_id="doc-1",
            doc_name="deploy-plan.md",
            markdown=markdown,
        )

        artifacts = extract_outline_artifacts(doc_tree)

        self.assertEqual(len(artifacts.stage_candidates), 2)
        self.assertEqual(artifacts.stage_candidates[0].heading_text, "部署前检查")
        self.assertEqual(artifacts.stage_candidates[1].heading_text, "回滚方案")
        self.assertEqual(len(artifacts.step_candidates), 3)
        self.assertEqual(artifacts.step_candidates[0].source_text, "确认版本兼容性。")
        self.assertEqual(artifacts.step_candidates[1].source_text, "检查集群节点状态")
        self.assertEqual(artifacts.step_candidates[2].source_text, "准备回滚包。")

    def test_build_document_outline_returns_single_doc_outline(self) -> None:
        markdown = """## 部署前检查
确认版本兼容性。"""
        doc_tree = build_doc_tree(
            doc_id="doc-2",
            doc_name="deploy-plan.md",
            markdown=markdown,
        )

        outline = build_document_outline(doc_tree)

        self.assertIsInstance(outline, DocumentOutline)
        self.assertEqual(outline.doc_id, "doc-2")
        self.assertEqual(len(outline.stages), 1)
        self.assertEqual(outline.stages[0].stage_id, "ST-001")
        self.assertEqual(outline.stages[0].summary, "部署前检查")
        self.assertEqual(len(outline.steps), 1)
        self.assertEqual(outline.steps[0].stage_id, "ST-001")
        self.assertEqual(outline.steps[0].goal, "确认版本兼容性。")
        self.assertEqual(outline.knowledge_needs, [])
        self.assertEqual(len(outline.stages[0].trace_refs), 1)
        self.assertEqual(len(outline.steps[0].trace_refs), 1)

    def test_build_document_outlines_preserves_document_isolation(self) -> None:
        doc_tree_1 = build_doc_tree(
            doc_id="doc-a",
            doc_name="a.md",
            markdown="## 阶段A\n步骤A\n",
        )
        doc_tree_2 = build_doc_tree(
            doc_id="doc-b",
            doc_name="b.md",
            markdown="## 阶段B\n步骤B\n",
        )

        outlines = build_document_outlines([doc_tree_1, doc_tree_2])

        self.assertEqual(len(outlines), 2)
        self.assertEqual([outline.doc_id for outline in outlines], ["doc-a", "doc-b"])
        self.assertEqual(outlines[0].stages[0].summary, "阶段A")
        self.assertEqual(outlines[1].stages[0].summary, "阶段B")
        self.assertEqual(outlines[0].steps[0].goal, "步骤A")
        self.assertEqual(outlines[1].steps[0].goal, "步骤B")

    def test_build_document_outline_with_llm_normalizer_populates_info_and_knowledge_need(self) -> None:
        markdown = """## 部署前检查
确认当前版本是否支持直接升级到目标版本。"""
        doc_tree = build_doc_tree(
            doc_id="doc-llm",
            doc_name="deploy-plan.md",
            summary="SDB 升级方案",
            markdown=markdown,
        )
        provider = FakeStructuredProvider(
            [
                {"stage_name": "precheck"},
                {
                    "goal": "确认当前版本与目标版本是否兼容",
                    "info": [
                        {"name": "current_version", "source": "input"},
                        {"name": "target_version", "source": "input"},
                    ],
                },
                {
                    "goal": "确认当前版本与目标版本是否兼容",
                    "info": [
                        {"name": "current_version", "source": "input"},
                        {"name": "target_version", "source": "input"},
                    ],
                },
                {
                    "intent": "version_compatibility",
                    "subject": "current_version_to_target_version",
                    "required_facts": ["current_version", "target_version"],
                },
            ]
        )
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertEqual(outline.stages[0].stage_name, "precheck")
        self.assertEqual(outline.steps[0].goal, "确认当前版本与目标版本是否兼容")
        self.assertEqual(
            [(item.name, item.source) for item in outline.steps[0].info],
            [("current_version", "input"), ("target_version", "input")],
        )
        self.assertEqual(len(outline.knowledge_needs), 1)
        self.assertEqual(outline.knowledge_needs[0].need_id, "KN-001")
        self.assertEqual(outline.knowledge_needs[0].intent, "version_compatibility")
        self.assertEqual(outline.knowledge_needs[0].required_facts, ["current_version", "target_version"])
        self.assertEqual(len(provider.requests), 4)
        self.assertIn("## 大纲提取角色", provider.requests[0].instructions or "")
        self.assertIn("## 输出契约", provider.requests[0].instructions or "")
        self.assertIn("## 开放式 knowledge intent 示例", provider.requests[2].instructions or "")

    def test_llm_normalizer_falls_back_when_structured_output_is_missing(self) -> None:
        markdown = """## 部署前检查
确认版本兼容性。"""
        doc_tree = build_doc_tree(
            doc_id="doc-fallback",
            doc_name="deploy-plan.md",
            markdown=markdown,
        )
        provider = FakeStructuredProvider([{}, {}, {}, {}])
        normalizer = LLMOutlineNormalizer(client=LLMClient(provider=provider))

        outline = build_document_outline(doc_tree, normalizer=normalizer)

        self.assertEqual(outline.stages[0].stage_name, "部署前检查")
        self.assertEqual(outline.steps[0].goal, "确认版本兼容性。")
        self.assertEqual(outline.steps[0].info, [])
        self.assertEqual(outline.knowledge_needs, [])


if __name__ == "__main__":
    unittest.main()
