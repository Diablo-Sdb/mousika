# Document Compilation 设计文档
 
## 1. 定义
 
Document Compilation 是把人工编写的 Markdown 文档集编译为结构化中间产物的过程，用于后续场景收敛与资产生成。
 
它不直接生成最终方案文档，而是把原始文档转换为稳定、可追溯、可合并的编译输入。
 
## 2. 输入与输出
 
### 输入
 
输入由两部分组成：
 
- `ScenarioContext`：描述本轮编译任务的场景边界。
- `DocumentSet`：统一转换为 Markdown 的文档集合。
 
当一次输入包含多个文档时，编译入口可以按批次接收整个 `DocumentSet`，但 `Document Outline Extraction` 必须按单文档执行。
每一轮 extraction 只处理一个文档对应的 `DocTree`，并只产出一个 `DocumentOutline`，以保证文档级上下文隔离。

```yaml
ScenarioContext:
  compile_id: CMP-001
  scenario_hint: production_deployment
  description: 这批文档是在不同生产系统上进行生产部署的方案文档

DocumentSet:
  documents:
    - doc_id: 6b0d8470-8f8c-4f4b-8df8-a7e83c71d8f6
      doc_name: deploy-plan.md
      doc_path: docs/deploy-plan.md
      summary: 系统A生产部署方案
      markdown: |
        ## 部署前检查
        部署前确认目标机器磁盘空间充足。
```
 
### 输出
 
输出为两类中间产物：
 
```yaml
CompileArtifacts:
  doc_trees: [...]
  units: [...]
```
 
分别回答：
 
- 原文结构是什么
- 原文表达了哪些语义单元
 
## 3. 核心流程
 
Document Compilation 由两个核心阶段组成，并可在后续继续接入跨文档对齐与聚合步骤：
 
1. `Build DocTree`：将 Markdown 解析为统一文档结构树。
2. `Document Outline Extraction`：从 `DocTree` 中提取文档阶段、核心步骤与对应知识需求。
3. `Align and Merge`：作为后续扩展步骤，用于对齐多文档中的同类单元。
 
## 4. 核心产物
 
### 4.1 DocTree
 
`DocTree` 是 Markdown 解析后的结构化结果，保留后续流程需要消费的节点内容，但不做语义判断。

```yaml
DocTree:
  doc_id: 6b0d8470-8f8c-4f4b-8df8-a7e83c71d8f6
  doc_name: deploy-plan.md
  doc_path: docs/deploy-plan.md
  summary: 系统A生产部署方案
  root:
    node_id: 550e8400-e29b-41d4-a716-446655440000
    node_type: document
    children:
      - node_id: 550e8400-e29b-41d4-a716-446655440001
        node_type: heading
        level: 2
        content: 部署前检查
      - node_id: 550e8400-e29b-41d4-a716-446655440002
        node_type: paragraph
        content_type: text
        content: 部署前确认目标机器磁盘空间充足。
```

关键字段：

- `doc_id`：文档的全局唯一 ID。
- `doc_name`：文档名称或文件名。
- `doc_path`：文档存储位置，可选。
- `summary`：文档用途或内容摘要，可选。
- `node_type`：节点的结构角色，如标题、段落、列表、表格、代码块。
- `content_type`：节点内容的数据类型，如 `text`、`sheet`、`code`、`container`。
- `content`：归一化后的正文或代码内容。
- `attrs`：少量必要结构属性，如代码语言、列表类型。
 
### 4.2 Document Outline Extraction
 
`Document Outline Extraction` 是把 `DocTree` 中的原文结构，提取为少量、可追溯的语义单元，用来表达这份方案文档的阶段、核心步骤，以及每个步骤需要的知识类型。
 
第一版只保留 3 类：
 
- `StageUnit`
- `Step`
- `KnowledgeNeedUnit`
 
```yaml
DocumentOutline:
  doc_id: 6b0d8470-8f8c-4f4b-8df8-a7e83c71d8f6
  stages:
    - stage_id: ST-001
      stage_name: precheck
      summary: 升级前检查
      trace_refs:
        - 550e8400-e29b-41d4-a716-446655440001
  steps:
    - stage_id: ST-001
      goal: 确认当前版本与目标版本是否兼容
      info:
        - name: current_version
          source: input
        - name: target_version
          source: input
      trace_refs:
        - 550e8400-e29b-41d4-a716-446655440002
  knowledge_needs:
    - need_id: KN-001
      step_goal: 确认当前版本与目标版本是否兼容
      intent: version_compatibility
      subject: current_version_to_target_version
      required_facts:
        - current_version
        - target_version
      trace_refs:
        - 550e8400-e29b-41d4-a716-446655440002
```
 
## 5. 核心数据结构
 
### 5.1 ScenarioContext
 
```yaml
ScenarioContext:
  compile_id: string
  scenario_hint: string
  description: string
```
 
### 5.2 DocTree
 
```yaml
DocTree:
  doc_id: string
  doc_name: string
  doc_path: string?
  summary: string?
  root: DocNode

DocNode:
  node_id: string
  node_type: document | heading | paragraph | bullet_list | ordered_list | list_item | code_block | table | quote
  content_type: container | text | sheet | code
  content: string?
  level: int?
  attrs: object?
  children: DocNode[]
```
 
### 5.3 Document Outline
 
#### 5.3.1 DocumentOutline
 
```yaml
DocumentOutline:
  doc_id: string
  stages: StageUnit[]
  steps: Step[]
  knowledge_needs: KnowledgeNeedUnit[]
```
 
#### 5.3.2 StageUnit
 
```yaml
StageUnit:
  stage_id: string
  stage_name: string
  summary: string
  trace_refs: string[]
```
 
字段说明：
 
- `stage_id`：唯一 ID。
- `stage_name`：归一化阶段名。
- `summary`：该阶段的简要概括。
- `trace_refs`：该阶段对应的原文节点 `node_id` 列表，作用域限定在当前 `DocumentOutline.doc_id` 内。
 
#### 5.3.3 Step
 
```yaml
Step:
  stage_id: string
  goal: string
  info:
    - name: string
      source: input | kb | derived
  trace_refs: string[]
```
 
字段说明：
 
- `stage_id`：所属阶段。
- `goal`：该步骤要完成的目标。
- `info`：完成该步骤所需的信息项列表。
- `info.name`：信息项名称。
- `info.source`：信息来源，只允许 `input`、`kb`、`derived`。
- `trace_refs`：该步骤对应的原文节点 `node_id` 列表，作用域限定在当前 `DocumentOutline.doc_id` 内。
 
#### 5.3.4 KnowledgeNeedUnit
 
```yaml
KnowledgeNeedUnit:
  need_id: string
  step_goal: string
  intent: string
  subject: string
  required_facts: string[]
  trace_refs: string[]
```
 
字段说明：
 
- `need_id`：唯一 ID。
- `step_goal`：所属步骤的目标表达。
- `intent`：需要哪类知识。
- `subject`：知识需求对象。
- `required_facts`：这类知识通常依赖哪些事实。
- `trace_refs`：该知识需求对应的原文节点 `node_id` 列表，作用域限定在当前 `DocumentOutline.doc_id` 内。
 
### 5.4 CompileArtifacts
 
```yaml
CompileArtifacts:
  doc_trees: DocTree[]
  outlines: DocumentOutline[]
```
 
## 6. Document Outline Extraction 规则
 
### 6.1 核心流程
 
`Document Outline Extraction` 建议按三步进行：
 
1. 先从 `heading` 路径和段落组织中识别文档阶段。
2. 再在每个阶段内部抽取核心步骤。
3. 最后为每个步骤识别其对应的知识需求。
 
### 6.2 先抽阶段，再抽步骤
 
不要直接从全文抽步骤。
先确定文档有哪些大阶段，再在每个阶段内抽核心步骤。
 
### 6.3 步骤是主对象
 
提取的核心不是句子，而是“作者在这个阶段想完成的关键动作”。
 
例如原文：
 
```text
升级前确认当前版本是否支持直接升级到目标版本。
```
 
不保留原句本身，而抽成一个步骤：
 
```text
goal = 确认当前版本与目标版本是否兼容
```
 
### 6.4 知识需求挂在步骤上
 
`KnowledgeNeedUnit` 不独立漂浮。
它必须附着在某个 `Step` 上，表示：写这个步骤时，需要什么知识类型。
 
### 6.5 原文只做 trace，不做 knowledge source
 
每个 unit 只记录它来自 `DocTree` 哪些节点。
`trace_refs` 只保存当前 `DocumentOutline.doc_id` 作用域内的 `node_id`，不重复包含 `doc_id`。
这些引用只是 trace，不代表知识依据。
 
### 6.6 文档级上下文隔离
 
`Document Outline Extraction` 以单文档为处理单位。
即使一次编译批量输入多个文档，每一轮 extraction 也只能读取一个 `DocTree`，并只生成一个对应的 `DocumentOutline`。
extraction 过程中不得混入同批其他文档的正文内容、候选单元或抽取结果。
多文档之间的共性收敛、对齐与聚合，只能在后续 `Align and Merge` 阶段进行。
 
### 6.7 阶段提取
 
从 `heading` 路径和段落组织中识别大阶段。
 
例如：
 
- “部署前检查” → `precheck`
- “实施步骤” → `execution`
- “回滚方案” → `rollback`
 
### 6.8 步骤提取
 
在每个阶段内部，从 `paragraph` / `list_item` / `code_block` 周边语境中抽核心动作。
 
判断标准很简单：
 
- 是否表达了一个明确动作。
- 是否是该阶段中的必要内容。
- 是否可归一为稳定步骤名。
 
### 6.9 知识需求提取
 
对每个步骤，继续问一个问题：
 
> 为了写出这个步骤，需要知道什么类型的知识？
 
例如：
 
步骤：
 
```text
goal = 确认当前版本与目标版本是否兼容
```
 
对应知识需求：
 
```yaml
intent: version_compatibility
subject: current_version_to_target_version
required_facts:
  - current_version
  - target_version
```
 
## 7. 极简示例
 
原文：
 
```markdown
## 升级前检查
 
- 确认当前版本是否支持直接升级到目标版本
- 检查集群节点状态是否正常
```
 
提取结果：
 
```yaml
doc_id: 6b0d8470-8f8c-4f4b-8df8-a7e83c71d8f6

stages:
  - stage_id: ST-001
    stage_name: precheck
    summary: 升级前检查
    trace_refs:
      - 550e8400-e29b-41d4-a716-446655440001

steps:
  - stage_id: ST-001
    goal: 确认当前版本与目标版本是否兼容
    info:
      - name: current_version
        source: input
      - name: target_version
        source: input
    trace_refs:
      - 550e8400-e29b-41d4-a716-446655440002

  - stage_id: ST-001
    goal: 检查集群关键节点状态
    info:
      - name: deployment_mode
        source: input
      - name: node_roles
        source: input
    trace_refs:
      - 550e8400-e29b-41d4-a716-446655440003

knowledge_needs:
  - need_id: KN-001
    step_goal: 确认当前版本与目标版本是否兼容
    intent: version_compatibility
    subject: current_version_to_target_version
    required_facts:
      - current_version
      - target_version
    trace_refs:
      - 550e8400-e29b-41d4-a716-446655440002

  - need_id: KN-002
    step_goal: 检查集群关键节点状态
    intent: node_health_validation
    subject: cluster_critical_nodes
    required_facts:
      - deployment_mode
      - node_roles
    trace_refs:
      - 550e8400-e29b-41d4-a716-446655440003
```
 
## 8. 职责边界
 
### 负责
 
- Markdown 文档解析
- 原文结构树构建
- 阶段、步骤与知识需求抽取
- 跨文档对齐与聚合
- 形成结构化中间产物
 
### 不负责
 
- 最终 Pack 生成
- 最终 KB 发布
- 运行时知识检索
- 最终方案文档生成
 
## 9. 一句话总结
 
Document Compilation 的本质，是把人工文档从“可阅读文本”编译成“可合并、可追溯、可收敛的结构化中间产物”。