# Knowledge Binding 设计文档

## 1. 定义

Knowledge Binding 是场景运行过程中，某个阶段、分支、章节或规则，对共享知识与环境事实的显式依赖声明。

它不保存知识正文，只定义六件事：

- 何时需要知识
- 在什么条件下激活该依赖
- 需要哪类知识
- 依赖哪些事实
- 结果能怎么用
- 失败时怎么处理

Knowledge Binding 的目标不是“让 Agent 去查知识”，而是：

> 规定 Agent 在什么位置、在什么条件下、基于哪些事实、以什么失败策略，使用哪类知识，并且只使用解析后的结果。

## 2. 设计边界

### 2.1 Pack

Pack 只保存 binding 声明，不内嵌大段知识。

### 2.2 Shared Knowledge Base

Shared KB 提供：

- 规范知识
- 事实模型
- 事实来源
- 可解析证据

### 2.3 Runtime

Runtime 负责：

- 触发 binding
- 判断是否满足激活条件
- 补齐 facts
- 解析知识
- 返回结果
- 执行门禁

### 2.4 LLM

LLM 不直接面对整个知识库。

LLM 只消费：

- binding 已解析结果
- 当前已确认事实
- 当前允许使用的证据与结论
- 当前待确认或阻塞项

因此，LLM 不是 knowledge binding 的执行者，只是 binding result 的消费者。

## 3. 核心原则

### 3.1 绑定的是“使用关系”，不是“知识内容”

binding 描述“如何使用知识”，不是“把知识复制进 Pack”。

### 3.2 先解 binding，再做生成

先解析出受控知识结果，再生成文档。

不能让模型先生成，再事后补依据。

### 3.3 knowledge 与 fact 必须一起绑定

很多知识只有在特定环境事实下才成立。

所以 binding 必须显式声明 `required_facts`。

### 3.4 缺失与冲突必须程序化处理

缺事实、缺证据、证据冲突，都不能交给模型自由发挥。

### 3.5 binding 只在满足激活条件时触发

binding 挂载在某个 `stage`、`branch`、`section` 或 `rule` 上，并不意味着它总是触发。

第一版只需要支持最小激活条件，用于表达：

- 某些 binding 只在特定操作类型下成立
- 某些 binding 只在特定部署模式下成立
- 某些 binding 只在当前位置真实相关时触发

## 4. 最小对象模型

binding 最小只保留 7 个字段：

- `id`
- `target`
- `activation`
- `intent`
- `required_facts`
- `usage`
- `failure`

其中：

- `activation` 用于说明 binding 在什么条件下真正触发。

第一版只支持最小表达能力，不引入复杂条件语言。

这 7 个字段已经足够支撑第一版系统。

## 5. YAML Schema

这里的 YAML 是 Pack 中 binding 的声明格式，不是 prompt。

### 5.1 最小 schema

```yaml
id: upgrade_compat_check

target:
  type: stage
  name: precheck

activation:
  when:
    operation_type: upgrade

intent: version_compatibility

required_facts:
  - current_version
  - target_version
  - deployment_mode

usage:
  sections:
    - applicability
    - risk
  evidence_required: true

failure:
  missing_fact: ask
  no_evidence: pending
  conflict: block
```

### 5.2 字段说明

#### `id`

binding 唯一标识。

作用：追踪、测试、审计。

#### `target`

说明 binding 挂在哪个位置。

第一版只保留四类：

- `stage`
- `branch`
- `section`
- `rule`

示例：

```yaml
target:
  type: section
  name: rollback
```

#### `activation`

说明 binding 在什么条件下才真正触发。

第一版只支持最简单的 `when` 结构，即“事实值匹配”。

示例：

```yaml
activation:
  when:
    operation_type: upgrade
    deployment_mode: cluster
```

含义是：只有当当前事实满足这些条件时，该 binding 才会被触发。

如果没有声明 `activation`，则默认在命中 `target` 时触发。

#### `intent`

说明要取哪类知识。

第一版必须受控枚举，不允许自由文本。

建议先固定为：

- `version_compatibility`
- `command_reference`
- `parameter_constraint`
- `risk_notice`
- `rollback_support`
- `validation_method`

这样做的目的不是限制能力，而是保证 resolver 可控。

#### `required_facts`

说明解析此 binding 前必须具备哪些事实。

第一版只声明“必须事实”，不区分可选事实。

常见 facts：

- `current_version`
- `target_version`
- `deployment_mode`
- `topology_role`
- `edition`
- `operation_type`

#### `usage`

说明 binding 结果允许怎么用。

第一版只保留两个约束：

- `sections`：可用于哪些输出章节
- `evidence_required`：是否必须带依据

示例：

```yaml
usage:
  sections:
    - rollback
  evidence_required: true
```

#### `failure`

说明失败策略。

第一版固定三种即可：

- `ask`：缺事实时补问
- `pending`：缺证据时输出待确认
- `block`：出现冲突时阻断生成

示例：

```yaml
failure:
  missing_fact: ask
  no_evidence: pending
  conflict: block
```

### 5.3 完整示例

```yaml
scenario: upgrade_plan

bindings:
  - id: upgrade_compat_check
    target:
      type: stage
      name: precheck
    activation:
      when:
        operation_type: upgrade
    intent: version_compatibility
    required_facts:
      - current_version
      - target_version
      - deployment_mode
    usage:
      sections:
        - applicability
        - risk
      evidence_required: true
    failure:
      missing_fact: ask
      no_evidence: pending
      conflict: block

  - id: rollback_support_check
    target:
      type: section
      name: rollback
    activation:
      when:
        operation_type: upgrade
    intent: rollback_support
    required_facts:
      - current_version
      - target_version
    usage:
      sections:
        - rollback
      evidence_required: true
    failure:
      missing_fact: ask
      no_evidence: pending
      conflict: block
```

## 6. 为什么 YAML 不能直接当提示词

因为 YAML 只是声明，不是执行。

如果把 YAML 直接塞给 agent，让模型自己理解并执行，会出现四个问题：

- 约束变软，模型可能不遵守
- 测试只能测结果，不能测 binding 是否真的执行
- 冲突与缺失处理不可控
- 无法形成可靠审计链路

所以系统必须有一个独立的 runtime resolver。

## 7. Runtime Resolver 原理

Resolver 是 runtime 中专门执行 knowledge binding 的组件。

它不负责写文档，只负责把 binding 解成一个受控知识结果。

可以把它理解为：

> binding 的执行器 + 门禁器

## 8. Runtime Resolver 的职责

Resolver 只做六件事：

### 8.1 识别当前应触发哪些 binding

根据当前运行位置触发：

- 当前 `stage`
- 当前 `branch`
- 当前 `section`
- 当前 `rule`

不是一次性解全部 binding，而是按当前位置逐步解。

### 8.2 判断 `activation` 是否满足

对于命中的 binding，先检查其激活条件是否满足。

第一版只支持最小判断：

- 当前事实字段存在
- 当前事实值等于声明值

如果不满足，则该 binding 本轮不触发。

### 8.3 检查 `required_facts`

对每个 binding，先检查 `required_facts` 是否齐全。

事实来源只允许来自三类：

- 用户已提供输入
- 运行时环境解析
- 已有任务上下文

如果缺失，则按 `failure.missing_fact` 执行。

第一版默认就是补问。

### 8.4 按 `intent` 去 Shared KB 解析知识

Resolver 根据 `intent` 选择知识通道，而不是让模型自由检索。

例如：

- `version_compatibility` → 兼容性知识域
- `command_reference` → 命令/参数知识域
- `rollback_support` → 回滚规则知识域

也就是说，binding 解知识的入口是 `intent`，不是 prompt。

### 8.5 生成 binding result

Resolver 输出的不是原始文档片段，而是一个规范化结果，包含：

- `binding_id`
- `status`
- `used facts`
- `evidence`
- 归一化结论
- 阻塞项或待确认项

这个结果是后续生成阶段唯一可见的知识输入。

### 8.6 执行 failure policy

Resolver 必须在运行时执行门禁：

- 缺事实 → 补问
- 缺证据 → 待确认
- 有冲突 → 阻断

这一步不能交给 LLM 判断。

## 9. Binding Result 结构

Resolver 的输出建议保持最小化。

同时，为避免不同 intent 的结果形状漂移，第一版应为每类 intent 定义最小结果契约。

这里的结果契约不是复杂 schema 系统，而只是约定：某类 intent 至少应返回哪些结论字段，以便生成阶段稳定消费。

成功解析示例：

```yaml
binding_id: upgrade_compat_check
status: resolved

facts:
  current_version: 5.0.3
  target_version: 5.2.1
  deployment_mode: cluster

evidence:
  - ref: kb://compatibility/upgrade_path
    claim: 5.0.x -> 5.2.x supported under cluster mode

result:
  supported: true
  notes:
    - must_check_preconditions
```

缺事实示例：

```yaml
binding_id: upgrade_compat_check
status: need_fact
missing_facts:
  - target_version
action: ask_user
```

冲突示例：

```yaml
binding_id: upgrade_compat_check
status: conflict
action: block
reason: evidence_conflict
```

## 10. Resolver 与生成阶段的关系

Resolver 的输出进入生成阶段前，必须做一次收口：

- 只暴露当前需要的 binding result
- 不暴露整个知识库
- 不暴露无关 binding
- 不允许模型跳过 result 自由扩展知识空间

因此生成阶段看到的不是：

- 原始手册
- 原始 KB 检索结果
- binding YAML 本体

而是：

- 当前已确认事实
- 当前已命中证据
- 当前允许得出的结论
- 当前待确认/阻塞项

这就是“受控知识使用”。

## 11. 编译阶段如何产出 binding

Compiler 对 binding 只做三件事。

### 11.1 识别依赖点

从人工方案文档中识别：

- 哪些步骤依赖规范知识
- 哪些章节必须有依据
- 哪些判断依赖环境事实

### 11.2 归一化

把自然语言经验归一化成：

- `target`
- `activation`
- `intent`
- `required_facts`
- `usage`
- `failure`

### 11.3 输出到 Pack

binding 成为 Pack Draft 的正式组成部分，并进入 review/test。

## 12. Review / Test 关注点

不需要复杂化，只测五件事：

### 12.1 是否漏绑

关键位置是否缺 binding。

### 12.2 facts 是否完整

binding 依赖的前提事实是否声明完整。

### 12.3 activation 是否合理

该 binding 是否被错误地声明为“总是触发”，或者缺少必要激活条件。

### 12.4 usage 是否越界

某个 binding result 是否被错误用于未授权 section。

### 12.5 failure 是否明确

缺事实、缺证据、冲突时是否都有固定行为。

## 13. 最小实现形态

第一版只需要三层：

### 13.1 Pack YAML

作用：声明 binding

特点：人可读、可 review、可版本化

### 13.2 Runtime Resolver

作用：执行 binding

特点：判断 activation、补 facts、解 intent、返回 result、执行业务门禁

### 13.3 Prompt Materializer

作用：把 binding result 压缩成当前步骤上下文

特点：LLM 只消费解析结果，不直接面对 KB

一句话：

> YAML 是声明，resolver 是执行，prompt 是结果投影。

## 14. 一句话总结

Knowledge Binding 不是“让 Agent 去查知识”，而是“规定 Agent 在什么位置、在什么条件下、基于哪些事实、以什么失败策略，使用哪类知识，并且只使用解析后的结果”。

## 编译过程示例

端到端短例子。

### 1. 原始输入

#### 1.1 人工方案文档片段

标题：SequoiaDB 升级实施方案

1. 升级前先确认当前版本是否支持直接升级到目标版本。
2. 如果是集群模式，执行前需要检查 Catalog、Coord、Data 节点状态。
3. 方案中必须包含风险说明、回滚方案、升级后验证步骤。
4. 如果升级路径无法确认，则暂停执行并补充确认。

#### 1.2 Shared Knowledge Base 片段

`[compatibility_matrix]`

- 5.0.x -> 5.2.x：支持直接升级
- 4.8.x -> 5.2.x：不支持直接升级

`[admin_guide]`

- 集群升级前必须检查 Catalog / Coord / Data 节点状态
- 任一关键节点异常，不建议执行升级

### 2. Compiler 提取结果

Compiler 不会直接把原文塞进 Pack，而是先抽成结构化依赖点。

#### 2.1 识别出的场景骨架

```yaml
scenario: sequoiadb_upgrade_plan

stages:
  - precheck
  - execution
  - rollback
  - validation

required_output_sections:
  - applicability
  - risk
  - rollback
  - validation
```

#### 2.2 识别出的知识依赖点

**依赖点 A：升级路径判断**

来源句子：

升级前先确认当前版本是否支持直接升级到目标版本。

抽取结果：

- 位置：`precheck`
- 类型：需要规范性判断
- 依赖 facts：
  - `current_version`
  - `target_version`

**依赖点 B：集群健康检查**

来源句子：

如果是集群模式，执行前需要检查 Catalog、Coord、Data 节点状态。

抽取结果：

- 位置：`precheck`
- 类型：条件性前置检查
- 依赖 facts：
  - `deployment_mode`

### 3. Compiler 生成的 bindings

#### 3.1 Binding 1：升级路径检查

```yaml
id: upgrade_path_check

target:
  type: stage
  name: precheck

intent: version_compatibility

required_facts:
  - current_version
  - target_version

usage:
  sections:
    - applicability
    - risk
  evidence_required: true

failure:
  missing_fact: ask
  no_evidence: pending
  conflict: block
```

#### 3.2 Binding 2：集群健康检查

```yaml
id: cluster_health_check

target:
  type: stage
  name: precheck

intent: risk_notice

required_facts:
  - deployment_mode

usage:
  sections:
    - applicability
    - execution
    - risk
  evidence_required: true

failure:
  missing_fact: ask
  no_evidence: pending
  conflict: block
```

### 4. 生成后的 Pack Draft

这里把场景骨架、输出要求、bindings 合到一个极小 Pack 里。

```yaml
pack_id: sequoiadb_upgrade_plan
version: draft-1

scenario:
  name: SequoiaDB Upgrade Plan

stages:
  - precheck
  - execution
  - rollback
  - validation

output:
  sections:
    - applicability
    - risk
    - rollback
    - validation

bindings:
  - id: upgrade_path_check
    target:
      type: stage
      name: precheck
    intent: version_compatibility
    required_facts:
      - current_version
      - target_version
    usage:
      sections:
        - applicability
        - risk
      evidence_required: true
    failure:
      missing_fact: ask
      no_evidence: pending
      conflict: block

  - id: cluster_health_check
    target:
      type: stage
      name: precheck
    intent: risk_notice
    required_facts:
      - deployment_mode
    usage:
      sections:
        - applicability
        - execution
        - risk
      evidence_required: true
    failure:
      missing_fact: ask
      no_evidence: pending
      conflict: block
```

### 5. 这个例子里真正发生的转换

原始文档里，只是经验性句子：

- 先确认升级路径
- 集群先检查节点状态
- 方案必须有风险/回滚/验证
- 不确定就暂停

编译后，变成了正式运行资产中的三类东西：

#### A. 场景骨架

定义有哪些 `stage`、有哪些输出 `section`。

#### B. binding

定义哪些位置依赖哪些知识和 facts。

#### C. failure policy

定义缺事实、缺证据、冲突时系统如何处理。

### 6. 为什么这就够支撑 runtime

因为 runtime 已经不需要再猜：

- 什么时候查知识
- 查哪类知识
- 依赖哪些输入
- 查不到怎么办
- 哪些章节必须引用依据

这些都已经在 Pack 里了。

runtime 只要：

- 进入 `precheck`
- 触发 `upgrade_path_check` 和 `cluster_health_check`
- 检查 facts 是否齐全
- 去 SKB 解出 result
- 把 result 提供给生成阶段

这个例子展示的不是“把文档转成 prompt”，而是“把人工经验转成 Pack 中可执行的 knowledge binding”。

## Review / Test 示例

### 1. 输入：待审核的 Pack Draft

沿用上一个例子里的两个 binding：

- `upgrade_path_check`
- `cluster_health_check`

Review / Test 的问题不是“这个 Pack 能不能跑”，而是：

> 这两个 binding 是否足够清晰、完整、可控，值得发布。

### 2. Review：人工审核看什么

#### 2.1 检查 `upgrade_path_check`

当前定义：

```yaml
id: upgrade_path_check
target:
  type: stage
  name: precheck
intent: version_compatibility
required_facts:
  - current_version
  - target_version
usage:
  sections:
    - applicability
    - risk
  evidence_required: true
failure:
  missing_fact: ask
  no_evidence: pending
  conflict: block
```

审核者会问三个问题：

**问题 1：事实是否够用**

这里要求：

- `current_version`
- `target_version`

如果 Shared KB 中的兼容矩阵还区分 `deployment_mode`，那这个 binding 就不完整。
因为同样的版本升级路径，在单机和集群下可能结论不同。

于是 Review 结论可能是：

> `required_facts` 缺少 `deployment_mode`，需退回修订。

**问题 2：usage 是否合理**

它当前允许写入：

- `applicability`
- `risk`

这通常合理。

但如果系统要求“升级路径结论也必须进入 execution 前置条件”，那么 `usage` 还不够完整。

**问题 3：failure 是否合理**

当前为：

- `no_evidence: pending`

如果这是高风险变更场景，审核者可能认为不够严格，应该直接 `block`。

也就是说：

- 普通知识缺失 → 可以 `pending`
- 核心兼容性依据缺失 → 应该 `block`

这就是 review 真正要收敛的地方。

#### 2.2 检查 `cluster_health_check`

当前定义：

```yaml
id: cluster_health_check
target:
  type: stage
  name: precheck
intent: risk_notice
required_facts:
  - deployment_mode
usage:
  sections:
    - applicability
    - execution
    - risk
  evidence_required: true
failure:
  missing_fact: ask
  no_evidence: pending
  conflict: block
```

审核者会发现一个明显问题：

> `intent: risk_notice` 太宽了。

因为这里真正要做的不是“写一条风险说明”，而是：

> 对集群模式执行前置健康检查要求进行约束。

所以更合理的 `intent` 可能应收敛为：

- `precheck_requirement`
- 或 `cluster_health_requirement`

否则 runtime resolver 很难知道应去哪个知识域解析。

于是 Review 结论可能是：

> 当前 `intent` 过于模糊，需改为更明确的受控类型。

### 3. Review 后的修订结果

经过审核，Pack Draft 被收敛成这样：

```yaml
pack_id: sequoiadb_upgrade_plan
version: draft-2

bindings:
  - id: upgrade_path_check
    target:
      type: stage
      name: precheck
    intent: version_compatibility
    required_facts:
      - current_version
      - target_version
      - deployment_mode
    usage:
      sections:
        - applicability
        - risk
      evidence_required: true
    failure:
      missing_fact: ask
      no_evidence: block
      conflict: block

  - id: cluster_health_check
    target:
      type: stage
      name: precheck
    intent: cluster_health_requirement
    required_facts:
      - deployment_mode
    usage:
      sections:
        - applicability
        - execution
        - risk
      evidence_required: true
    failure:
      missing_fact: ask
      no_evidence: pending
      conflict: block
```

这个修订有两个关键变化：

- `upgrade_path_check` 增加了 `deployment_mode`
- `cluster_health_check` 的 `intent` 从模糊的 `risk_notice` 收敛成更明确的 `cluster_health_requirement`

### 4. Test：系统测试怎么测

这里不测大而全，只测最关键的三类情况。

#### 4.1 测试一：缺 facts 时是否正确补问

测试输入：

```yaml
current_version: 5.0.3
deployment_mode: cluster
```

缺少：

- `target_version`

期望结果：

```yaml
binding_id: upgrade_path_check
status: need_fact
missing_facts:
  - target_version
action: ask_user
```

这类测试验证的不是知识正确性，而是：

> binding 是否真的把 `required_facts` 当成强前提。

#### 4.2 测试二：知识命中后是否形成正确 result

测试输入：

```yaml
current_version: 5.0.3
target_version: 5.2.1
deployment_mode: cluster
```

SKB 命中：

> 5.0.x -> 5.2.x：支持直接升级

期望结果：

```yaml
binding_id: upgrade_path_check
status: resolved
result:
  supported: true
```

如果 resolver 输出的是一堆原始段落，而不是一个规范化结论，那就说明 binding 还没有真正落地。

#### 4.3 测试三：冲突时是否阻断

假设 SKB 中出现冲突：

- 文档 A：5.0.x -> 5.2.x 支持直接升级
- 文档 B：5.0.x -> 5.2.x 在 cluster 模式下不建议直接升级

期望结果：

```yaml
binding_id: upgrade_path_check
status: conflict
action: block
reason: evidence_conflict
```

这类测试非常关键。

它证明 runtime 不是“看到两条规则就让 LLM 自己融合”，而是严格执行 failure policy。

### 5. 发布门槛

当 Review 和 Test 都通过后，这个 Pack Draft 才能变成 Published Pack。

这里最小发布门槛可以压缩成四条：

#### 5.1 关键位置无漏绑

比如 `precheck` 阶段中，升级路径判断和集群健康检查都已显式绑定。

#### 5.2 facts 声明完整

resolver 不需要额外猜测前提。

#### 5.3 intent 足够清晰

resolver 能稳定找到对应知识域。

#### 5.4 failure policy 明确

缺失、冲突时行为固定，不依赖模型临场判断。

### 6. 这个例子想说明什么

这个例子最关键的不是“多了一个 review/test 环节”，而是：

> binding 不是 Compiler 顺手生成的一段配置，而是需要经过收敛的正式运行合同。

也就是说，Compiler 产出的是候选 binding；
Review / Test 决定它是否足够清楚、完整、可控，能不能成为 Published Pack 的一部分。

### 7. 一句话串起来

完整链路现在就是：

> 人工经验 -> Compiler 抽 binding -> Review 修边界 -> Test 验行为 -> Published Pack -> Runtime 消费 binding