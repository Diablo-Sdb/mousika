import unittest

from mousika.document_compilation import ContentType, NodeType, build_doc_tree


class BuildDocTreeTestCase(unittest.TestCase):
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

        tree = build_doc_tree(doc_id="DOC-001", markdown=markdown)

        self.assertEqual(tree.doc_id, "DOC-001")
        self.assertEqual(tree.root.node_type, NodeType.DOCUMENT)
        self.assertEqual(tree.root.node_id, "N0")

        heading = tree.root.children[0]
        self.assertEqual(heading.node_type, NodeType.HEADING)
        self.assertEqual(heading.level, 2)
        self.assertEqual(heading.content, "部署前检查")

        paragraph = tree.root.children[1]
        self.assertEqual(paragraph.node_type, NodeType.PARAGRAPH)
        self.assertEqual(paragraph.content_type, ContentType.TEXT)
        self.assertEqual(paragraph.content, "部署前确认目标机器磁盘空间充足。")

        bullet_list = tree.root.children[2]
        self.assertEqual(bullet_list.node_type, NodeType.BULLET_LIST)
        self.assertEqual(bullet_list.attrs["ordered"], False)
        self.assertEqual(len(bullet_list.children), 2)
        self.assertEqual(bullet_list.children[0].node_type, NodeType.LIST_ITEM)
        self.assertEqual(bullet_list.children[0].children[0].content, "检查磁盘空间")
        self.assertEqual(bullet_list.children[1].children[0].content, "检查网络连通性")

        code_block = tree.root.children[3]
        self.assertEqual(code_block.node_type, NodeType.CODE_BLOCK)
        self.assertEqual(code_block.content_type, ContentType.CODE)
        self.assertEqual(code_block.attrs["lang"], "bash")
        self.assertEqual(code_block.content, "kubectl get pods\n")

        quote = tree.root.children[4]
        self.assertEqual(quote.node_type, NodeType.QUOTE)
        self.assertEqual(len(quote.children), 1)
        self.assertEqual(quote.children[0].node_type, NodeType.PARAGRAPH)
        self.assertEqual(quote.children[0].content, "需要提前确认变更窗口")

        table = tree.root.children[5]
        self.assertEqual(table.node_type, NodeType.TABLE)
        self.assertEqual(table.content_type, ContentType.SHEET)
        self.assertEqual(table.attrs["headers"], ["项目", "值"])
        self.assertEqual(table.attrs["rows"], [["环境", "生产"], ["区域", "华东"]])
        self.assertEqual(table.attrs["aligns"], [None, None])


if __name__ == "__main__":
    unittest.main()
