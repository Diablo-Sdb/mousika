# OpenAI Codex Provider 设计文档

## 1. 文档定位

本文档用于回答以下问题：

1. `mousika` 为什么需要单独设计 OpenAI Codex provider。
2. OpenAI Codex provider 与当前 `LLMClient` facade 的关系是什么。
3. 如果参考 `nanobot` 的实现方案，`mousika` 应该抽取哪些稳定层次。
4. OpenAI Codex provider 在第一版应支持哪些能力，不应承担哪些职责。
5. 后续如何从最小可用实现演进到支持 tools、skills 和结构化结果的完整运行时能力。

本文是 **OpenAI Codex provider 的专题设计文档**。

它不替代顶层设计，也不直接定义 Pack、Knowledge Binding 或 Production Agent 的完整运行时逻辑；它只讨论：

> **`mousika` 如何以可控、可演进的方式接入基于 OAuth 的 OpenAI Codex provider，并为后续受控 agent 运行时预留统一接口。**

---

## 2. 设计背景

### 2.1 当前 `mousika` 的 LLM 路线

当前 `mousika` 在 `src/mousika/llm/client.py` 中已经存在一个 `LLMClient` 抽象。

这一路线的特点是：

- `LLMClient` 作为上层 facade，对调用方隐藏具体 provider 细节。
- 默认通过 `OpenAICodexProvider` 执行生成。
- 当前接口天然支持：
  - `model`
  - `reasoning_effort`
  - `tools`
  - `skills`
  - `output_schema`
  - `session_config`
  - `run_options`

这说明 `mousika` 当前并不是从零开始做 LLM 抽象，而是已经完成了从单一路径客户端到 provider facade 的第一步收敛。

### 2.2 为什么还需要 OpenAI Codex provider

尽管当前已有 `LLMClient`，但 OpenAI Codex OAuth 接入仍然有独立设计价值，原因在于：

- `LLMClient` 负责维持稳定的高层调用接口。
- 基于 OAuth 的 OpenAI Codex backend-api 路线负责具体协议落地。
- tools、skills、结构化输出等能力仍需要在 provider 之上继续演进。

因此，本设计强调：不应把 OAuth backend-api 细节泄漏到调用方，而应继续由 provider 层承接。

更合理的做法是：

- 保持 `LLMClient` 作为稳定 facade。
- 由 **OpenAI Codex provider** 专门负责：
  - OAuth token 获取
  - backend-api 调用
  - 结构化响应解析
  - 后续 tool / skill 兼容层

### 2.3 参考实现：`nanobot`

`nanobot` 的 OpenAI Codex 方案提供了一个有价值的参考：

- 使用 `oauth-cli-kit` 处理 OAuth 登录与 token 读取。
- 使用 `httpx` 直接调用 `https://chatgpt.com/backend-api/codex/responses`。
- 使用独立的转换与解析层，把 Responses 风格协议转为统一内部对象。
- 在 provider 之上继续叠加 tool calling、skills、agent loop 等高层能力。

这个方案的价值不在于逐行照搬，而在于它清晰地区分了三层：

- **鉴权与协议层**
- **结构化 provider 层**
- **agent 能力层**

这与 `mousika` 当前文档中强调的“模块职责清晰、运行期受控执行”的设计原则是一致的。

---

## 3. 一句话定义

> **OpenAI Codex provider 是 `mousika` 中一条独立的 LLM provider 接入路径，用于以 OAuth 身份访问 ChatGPT / Codex backend-api，并将原始 Responses 风格协议转换为受控、可测试、可演进的内部调用结果。**

---

## 4. 设计目标

OpenAI Codex provider 的设计目标不是“再封装一个能发请求的 HTTP 客户端”，而是提供一个：

- 可登录
- 可鉴权
- 可调用
- 可结构化解析
- 可与后续 tools / skills 兼容
- 可测试
- 可逐步演进

的 provider 基础层。

### 4.1 第一版目标

第一版建议只实现以下能力：

1. 通过 `oauth-cli-kit` 获取有效 token。
2. 向 OpenAI Codex backend-api 发起同步或流式文本生成请求。
3. 解析文本输出、finish reason、基础 usage。
4. 在最小范围内支持 tool schema 透传与 tool call 解析。
5. 为 CLI 登录和后续运行时接入提供统一 provider 接口。

### 4.2 第一版不承担的职责

第一版不应承担：

- 完整的 agent loop 调度。
- 通用工作流编排。
- 完整的 Pack 解释执行。
- Skills 自动发现与渐进加载。
- Shared Knowledge Base 查询。
- 任意 provider 的统一抽象体系。

也就是说，第一版的定位应是：

> **把 OpenAI Codex backend-api 接入为一个稳定的、最小可用的 provider。**

---

## 5. 为什么必须单独建 provider，而不是把逻辑散落在 CLI 中

如果把 OpenAI Codex OAuth 登录和 backend-api 调用逻辑直接写在 CLI 中，会带来几个问题：

### 5.1 协议细节泄漏到入口层

CLI 本应负责：

- 参数解析
- 用户交互
- 输出展示
- 错误码映射

而不应负责：

- OAuth token 生命周期
- backend-api 请求头拼装
- SSE 解析
- tool call 结构化

### 5.2 无法复用到运行时系统

`mousika` 的长期目标并不是一个单一的测试 CLI，而是受控的运行时系统。

如果协议逻辑停留在 CLI：

- 未来无法平滑复用到 Compiler / Production Agent。
- 无法独立测试 provider。
- 无法支撑 tools、skills 和结构化输出的演进。

### 5.3 难以定义边界

OAuth 登录、token 获取、provider 请求、结构化解析分别是不同职责。

如果不单独建 provider，这些边界会全部混在一起，后续演进代价很高。

---

## 6. 设计原则

### 6.1 登录与调用解耦

`login` 不是 provider 本身。

建议拆分为两层：

- **Auth Access Layer**：负责通过 `oauth-cli-kit` 获取 token。
- **Provider Layer**：负责使用 token 调 backend-api。

这样做的好处是：

- CLI 可以触发登录。
- Provider 也可以直接复用本地 token。
- 后续测试时可分别替换 token provider 和 HTTP 调用层。

### 6.2 先结构化，再暴露给上层

OpenAI Codex backend-api 返回的是 Responses 风格事件流和原始字段。

上层不应直接操作这些原始字段。

应先转换成 `mousika` 内部对象，再供上层消费。

### 6.3 协议适配层与业务层分离

需要明确区分：

- 哪些字段属于 OpenAI Codex backend-api 私有协议。
- 哪些字段属于 `mousika` 内部稳定接口。

否则未来 backend-api 变化时，影响面会扩散到业务代码。

### 6.4 先支持最小 tool calling，再考虑 skills

`nanobot` 的经验说明：

- tool calling 是 provider 层需要尽早考虑的能力。
- skills 更适合作为上层运行时上下文能力，而不是 provider 直接承担。

因此，第一版 provider 可以预留：

- `tools` 透传
- `tool_choice` 透传
- tool call 解析

但不应把 skill 发现和 skill 装载硬编码进 provider。

### 6.5 与现有 `LLMClient` 并存，而不是立刻替换

当前 `mousika` 的 `LLMClient` 已经作为 facade 绑定到 provider 体系之上。

在当前阶段，应保持两层分工：

- **高层 `LLMClient` facade**：继续服务当前调用方。
- **底层 OpenAI Codex provider 路线**：负责 OAuth backend-api 与后续受控 runtime 能力承载。

---

## 7. 建议的模块划分

建议在 `src/mousika/llm/` 下引入新的 provider 相关子模块。

### 7.1 建议目录结构

```text
src/mousika/llm/
|-- __init__.py
|-- client.py
|-- codex_provider/
|   |-- __init__.py
|   |-- auth.py
|   |-- models.py
|   |-- converters.py
|   |-- parsing.py
|   `-- provider.py
```

### 7.2 各模块职责

#### `auth.py`

负责：

- 调用 `oauth-cli-kit`
- 获取本地 token
- 处理“未登录”或“token 无效”错误

不负责：

- HTTP 请求
- CLI 输出
- SSE 解析

#### `models.py`

负责定义内部稳定数据对象，例如：

- `CodexTokenView`
- `CodexToolCall`
- `CodexProviderResponse`
- `CodexStreamEvent`

#### `converters.py`

负责：

- 将 `mousika` 内部 message / tool schema 转换为 backend-api 请求体
- 把高层消息结构映射为 Responses 风格 `input`

#### `parsing.py`

负责：

- 解析 SSE 事件流
- 拼接文本 delta
- 聚合 function call arguments
- 产出结构化 tool call 和 finish reason

#### `provider.py`

负责：

- 组织一次完整调用
- 拼接请求头
- 发起 HTTP 请求
- 调用 converters / parsing
- 返回统一 provider 响应对象

---

## 8. 最小对象模型

第一版建议不要一上来引入过多抽象，但至少要有一个稳定的 provider 返回对象。

### 8.1 `CodexProviderResponse`

建议最小字段：

```yaml
CodexProviderResponse:
  text: string?
  finish_reason: string
  tool_calls: list
  usage:
    input_tokens: int?
    output_tokens: int?
    total_tokens: int?
  raw_response: object?
```

字段含义：

- `text`：最终文本输出。
- `finish_reason`：归一化结束原因，如 `stop`、`length`、`tool_calls`、`error`。
- `tool_calls`：结构化后的工具调用列表。
- `usage`：基础 token 使用信息。
- `raw_response`：原始响应或可追踪中间结果。

### 8.2 `CodexToolCall`

建议最小字段：

```yaml
CodexToolCall:
  id: string
  name: string
  arguments: object
```

第一版先只保留这三个字段即可。

---

## 9. 请求模型设计

结合 `nanobot` 的实现与当前 backend-api 形态，OpenAI Codex provider 的请求大致包含三部分。

### 9.1 请求头

核心字段：

- `Authorization: Bearer <access_token>`
- `chatgpt-account-id: <account_id>`
- `OpenAI-Beta: responses=experimental`
- `accept: text/event-stream`
- `content-type: application/json`

其中：

- `Authorization` 和 `chatgpt-account-id` 是身份上下文。
- `OpenAI-Beta` 说明这是 Responses 风格的实验性协议。
- `accept` 与 `stream=true` 一起决定采用 SSE 流式返回。

### 9.2 请求体顶层字段

建议第一版支持以下字段：

- `model`
- `store`
- `stream`
- `instructions`
- `input`
- `reasoning`
- `include`
- `tools`
- `tool_choice`
- `parallel_tool_calls`

### 9.3 请求体中的 `input`

`input` 应采用 Responses 风格结构，而不是简单字符串。

建议支持：

- 用户文本消息
- 历史 assistant 文本
- 历史 function call
- 历史 function call output

第一版即使暂时不完整支持多轮，也应优先把转换层抽出来，而不是把 prompt 直接拼成单字符串。

---

## 10. 响应解析设计

### 10.1 为什么要单独解析层

OpenAI Codex backend-api 的流式响应不是简单文本流。

其中至少可能包含：

- 文本增量
- function call 参数增量
- output item 结束事件
- response 完成事件
- 错误事件

因此，不能只做“边读边拼字符串”的简单实现。

### 10.2 建议解析结果

解析层至少要输出：

- 完整文本
- 完整 tool call 列表
- finish reason
- usage
- 原始事件摘要或最终 response

### 10.3 finish reason 归一化

建议对 backend-api 的状态做统一映射，例如：

- `completed` -> `stop`
- `incomplete` -> `length`
- `failed` -> `error`
- `cancelled` -> `error`

这样上层无需依赖底层私有状态字符串。

### 10.4 tool arguments 的容错

从 `nanobot` 的经验看，tool arguments 在流式场景下可能出现：

- 半截 JSON
- 非法 JSON
- done 事件补齐

因此建议：

- 先缓存字符串增量
- 完整结束后再解析 JSON
- 无法解析时，返回结构化错误或保留原始字符串

第一版不一定要引入额外 JSON 修复依赖，但接口上应为容错预留空间。

---

## 11. 与 tools 的关系

### 11.1 provider 层需要支持什么

provider 层建议负责：

- 接收工具 schema 列表
- 转换为 backend-api 所需格式
- 解析返回的 tool calls

### 11.2 provider 层不应负责什么

provider 层不应负责：

- 实际工具执行
- 工具权限管理
- 工具结果持久化
- 工具调度策略

这些应属于更上层的 runtime / agent loop。

### 11.3 为什么第一版仍建议保留 tools 接口

即使第一版暂时没有完整 agent loop，也建议 provider 预留 `tools` 接口，因为：

- backend-api 原生支持 function calling。
- 后续 runtime 若要支持知识查询、事实采集、文件读写，tool calling 是天然基础。
- 如果第一版完全忽略 tools，后续接口会发生不必要的破坏性变化。

---

## 12. 与 skills 的关系

### 12.1 参考 `nanobot` 的分层

`nanobot` 中 skills 本质上不是 provider 内部功能，而是 agent 运行时的上下文能力层。

它们通常表现为：

- `SKILL.md` 文档
- frontmatter 元数据
- 渐进加载
- 与运行环境、工具能力的绑定

### 12.2 `mousika` 中的建议边界

对于 `mousika` 而言，OpenAI Codex provider 不应直接负责：

- skill 目录扫描
- skill 可用性判断
- skill 摘要构建
- skill 自动注入规则

更合理的边界是：

- provider 只接受 `skills` 作为上层已经准备好的运行时输入。
- skills 的发现、筛选、绑定和装配放在更上层的 runtime 模块中。

### 12.3 为什么仍要在设计中提到 skills

因为当前 `LLMClient` 已经存在 `skills` 参数位。

这意味着：

- `mousika` 的高层运行时未来大概率需要技能型上下文能力。
- OpenAI Codex provider 设计时应避免堵死这条演进路线。

因此建议：

- 第一版 provider 接口中保留 `skills` 入参位置是可以的。
- 但第一版先不定义 provider 内部如何理解 skill 文档。

---

## 13. 与当前 `LLMClient` 的关系

### 13.1 二者不是同一层抽象

当前 `LLMClient` 更像是：

- 一个面向上层调用方的高层 facade

而本文设计的 OpenAI Codex provider 更像是：

- 一个直接面向 backend-api 协议的底层 provider

因此不建议立即将二者强行合并成一个类。

### 13.2 建议关系

当前建议关系如下：

- `LLMClient`：作为稳定 facade，对调用方暴露统一生成接口
- `OpenAICodexProvider`：作为当前默认 provider，实现 backend-api 协议

中期再视情况决定：

- 是否在更高层引入统一 provider 抽象
- 是否让 `LLMClient` 退化为 facade
- 是否引入 provider registry 与多 provider 选择机制

### 13.3 为什么不建议直接替换

直接替换的风险包括：

- 当前已有调用方行为变化过大
- 高层 facade、provider、runtime 三层边界若一次性同时调整，容易导致后续演进失控
- CLI、测试和环境变量语义会被一次性打散

因此应先做增量接入，再做架构收敛。

---

## 14. 推荐的数据流

### 14.1 登录流

```mermaid
flowchart LR
    U[CLI login] --> A[oauth-cli-kit]
    A --> T[Local token cache]
```

说明：

- CLI 只负责触发登录和展示结果。
- token 的真实获取与缓存由 `oauth-cli-kit` 负责。

### 14.2 调用流

```mermaid
flowchart LR
    C[Caller / Runtime] --> P[OpenAICodexProvider]
    P --> AT[Token Access Layer]
    AT --> TK[oauth-cli-kit get_token]
    P --> CV[Request Converters]
    CV --> API[chatgpt.com/backend-api/codex/responses]
    API --> PS[Response Parser]
    PS --> R[CodexProviderResponse]
```

说明：

- 调用方不直接碰 token。
- 调用方不直接碰 backend-api 原始事件。
- 所有协议细节由 provider 内部封装。

---

## 15. 测试策略

### 15.1 单元测试

第一版建议至少覆盖：

- token 获取成功与失败
- 请求头构造正确
- 请求体中 `model` / `instructions` / `input` / `tools` 正确映射
- 响应文本解析正确
- tool call 参数解析正确
- finish reason 映射正确

### 15.2 CLI 测试

建议覆盖：

- 未安装 `oauth-cli-kit` 时的报错
- `login` 命令成功提示
- `login` 命令失败提示

### 15.3 集成测试

第一版可以不做真实外部集成测试，但至少应预留：

- 通过 mock HTTP 响应模拟 SSE 事件流
- 验证 provider 从原始事件到结构化结果的完整链路

---

## 16. 演进路线

### 16.1 Phase 1：最小可用 provider

目标：

- `oauth-cli-kit` 登录
- backend-api 文本生成
- 基础响应解析
- CLI 最小接入

### 16.2 Phase 2：结构化 tool calling

目标：

- `tools` schema 透传
- function call 解析
- tool result 回灌协议支持

### 16.3 Phase 3：统一 provider 抽象

目标：

- 梳理 `LLMClient` 与 provider 的边界
- 考虑是否引入统一 `Provider` 接口
- 支持多 provider 注册、选择与能力声明

### 16.4 Phase 4：运行时能力接入

目标：

- skills 装配
- 受控 tool execution
- 与 Pack / Knowledge Binding / Runtime 集成

---

## 17. 职责边界总结

### 17.1 OpenAI Codex provider 负责

- 通过 token access layer 获取可用身份
- 组装 backend-api 请求
- 解析文本、tool calls、finish reason、usage
- 向上层暴露稳定的 provider 响应对象

### 17.2 OpenAI Codex provider 不负责

- 登录交互界面设计
- 完整 agent loop
- skills 发现与加载
- tools 执行与权限治理
- Shared Knowledge Base 查询
- Pack 解释执行

### 17.3 CLI 负责

- 参数解析
- 登录触发
- 用户输出和错误码

### 17.4 上层 runtime 负责

- 消息历史管理
- tools 执行编排
- skills 装配
- 知识绑定与 Pack 约束执行

---

## 18. 一句话总结

> **`mousika` 中的 OpenAI Codex provider 应被设计为一条独立于当前 `LLMClient` 的 OAuth backend-api 接入路径：它向下封装 `oauth-cli-kit` 与 Codex Responses 协议细节，向上暴露稳定的结构化 provider 结果，并为后续 tools、skills 与受控 runtime 演进预留清晰边界。**
