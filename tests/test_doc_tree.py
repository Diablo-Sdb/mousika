import unittest
from uuid import UUID

from mousika.document_compilation import ContentType, NodeType, build_doc_tree


class BuildDocTreeTestCase(unittest.TestCase):
    def assert_valid_uuid(self, value: str) -> None:
        self.assertEqual(str(UUID(value)), value)

    def test_build_doc_tree_parses_core_block_elements(self) -> None:
        markdown = """## 部署前检查
部署前确认目标机器磁盘空间充足。

- 检查磁盘空间
- 检查网络连通性

```bash
kubectl get pods
```

> 需要提前确认变更窗口

| 项目 | 值 |
| --- | --- |
| 环境 | 生产 |
| 区域 | 华东 |
"""

        tree = build_doc_tree(
            doc_id="6b0d8470-8f8c-4f4b-8df8-a7e83c71d8f6",
            doc_name="deploy-plan.md",
            doc_path="docs/deploy-plan.md",
            summary="系统A生产部署方案",
            markdown=markdown,
        )

        self.assertEqual(tree.doc_id, "6b0d8470-8f8c-4f4b-8df8-a7e83c71d8f6")
        self.assertEqual(tree.doc_name, "deploy-plan.md")
        self.assertEqual(tree.doc_path, "docs/deploy-plan.md")
        self.assertEqual(tree.summary, "系统A生产部署方案")
        self.assertEqual(tree.root.node_type, NodeType.DOCUMENT)
        self.assert_valid_uuid(tree.root.node_id)

        heading = tree.root.children[0]
        self.assertEqual(heading.node_type, NodeType.HEADING)
        self.assert_valid_uuid(heading.node_id)
        self.assertEqual(heading.level, 2)
        self.assertEqual(heading.content, "部署前检查")

        paragraph = tree.root.children[1]
        self.assertEqual(paragraph.node_type, NodeType.PARAGRAPH)
        self.assert_valid_uuid(paragraph.node_id)
        self.assertEqual(paragraph.content_type, ContentType.TEXT)
        self.assertEqual(paragraph.content, "部署前确认目标机器磁盘空间充足。")

        bullet_list = tree.root.children[2]
        self.assertEqual(bullet_list.node_type, NodeType.BULLET_LIST)
        self.assertEqual(bullet_list.attrs["ordered"], False)
        self.assert_valid_uuid(bullet_list.node_id)
        self.assertEqual(len(bullet_list.children), 2)
        self.assertEqual(bullet_list.children[0].node_type, NodeType.LIST_ITEM)
        self.assert_valid_uuid(bullet_list.children[0].node_id)
        self.assert_valid_uuid(bullet_list.children[0].children[0].node_id)
        self.assertEqual(bullet_list.children[0].children[0].content, "检查磁盘空间")
        self.assert_valid_uuid(bullet_list.children[1].node_id)
        self.assert_valid_uuid(bullet_list.children[1].children[0].node_id)
        self.assertEqual(bullet_list.children[1].children[0].content, "检查网络连通性")

        code_block = tree.root.children[3]
        self.assertEqual(code_block.node_type, NodeType.CODE_BLOCK)
        self.assert_valid_uuid(code_block.node_id)
        self.assertEqual(code_block.content_type, ContentType.CODE)
        self.assertEqual(code_block.attrs["lang"], "bash")
        self.assertEqual(code_block.content, "kubectl get pods\n")

        quote = tree.root.children[4]
        self.assertEqual(quote.node_type, NodeType.QUOTE)
        self.assert_valid_uuid(quote.node_id)
        self.assertEqual(len(quote.children), 1)
        self.assertEqual(quote.children[0].node_type, NodeType.PARAGRAPH)
        self.assert_valid_uuid(quote.children[0].node_id)
        self.assertEqual(quote.children[0].content, "需要提前确认变更窗口")

        table = tree.root.children[5]
        self.assertEqual(table.node_type, NodeType.TABLE)
        self.assertEqual(table.content_type, ContentType.SHEET)
        self.assert_valid_uuid(table.node_id)
        self.assertEqual(table.attrs["headers"], ["项目", "值"])
        self.assertEqual(table.attrs["rows"], [["环境", "生产"], ["区域", "华东"]])
        self.assertEqual(table.attrs["aligns"], [None, None])

        all_node_ids = [
            tree.root.node_id,
            heading.node_id,
            paragraph.node_id,
            bullet_list.node_id,
            bullet_list.children[0].node_id,
            bullet_list.children[0].children[0].node_id,
            bullet_list.children[1].node_id,
            bullet_list.children[1].children[0].node_id,
            code_block.node_id,
            quote.node_id,
            quote.children[0].node_id,
            table.node_id,
        ]
        self.assertEqual(len(all_node_ids), len(set(all_node_ids)))

    def test_build_doc_tree_skips_xitong_huanjing_peizhi_section(self) -> None:
        markdown = """# 概述
概述内容

# 系统环境配置（扩容机器操作）
## 机器配置检查
检查项A

## 修改hostname
执行hostname修改

# 安装数据库
## SequoiaDB安装
执行安装
"""

        tree = build_doc_tree(
            doc_id="doc-skip-section",
            doc_name="deploy-plan.md",
            markdown=markdown,
        )

        root_texts = [(node.node_type, node.content, node.level) for node in tree.root.children]
        self.assertEqual(
            root_texts,
            [
                (NodeType.HEADING, "概述", 1),
                (NodeType.PARAGRAPH, "概述内容", None),
                (NodeType.HEADING, "安装数据库", 1),
                (NodeType.HEADING, "SequoiaDB安装", 2),
                (NodeType.PARAGRAPH, "执行安装", None),
            ],
        )


if __name__ == "__main__":
    unittest.main()
