from __future__ import annotations

from mousika.llm.prompts import PromptBuilder, PromptSection, PromptSpec


OUTLINE_INFO_SOURCES = ("input", "kb", "derived")

_STAGE_NAME_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "stage_name": {"type": "string"},
    },
    "required": ["stage_name"],
    "additionalProperties": False,
}

_STEP_NORMALIZATION_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "goal": {"type": "string"},
        "info": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "source": {"type": "string", "enum": list(OUTLINE_INFO_SOURCES)},
                },
                "required": ["name", "source"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["goal"],
    "additionalProperties": False,
}

_KNOWLEDGE_NEED_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string"},
        "subject": {"type": "string"},
        "required_facts": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["intent", "subject", "required_facts"],
    "additionalProperties": False,
}


class OutlineExtractionPromptBuilder:
    def __init__(
        self,
        *,
        builder: PromptBuilder,
        scenario_hint: str | None = None,
        scenario_description: str | None = None,
    ) -> None:
        self._builder = builder
        self._scenario_hint = scenario_hint
        self._scenario_description = scenario_description

    def build_stage_name_prompt(self, *, heading_text: str, doc_summary: str | None = None) -> PromptSpec:
        context_sections = self._build_document_context_sections(doc_summary=doc_summary)
        context_sections.append(PromptSection(title="Heading", content=heading_text))
        if doc_summary:
            context_sections.append(
                PromptSection(title="Normalization Goal", content="只返回归一化后的阶段名，不要输出解释。")
            )
        return self._builder.build(
            task=(
                "将当前文档中的阶段标题归一化为稳定的阶段名。"
                "优先使用稳定、可复用的运维阶段标签，而不是直接照抄原标题。"
            ),
            context_sections=context_sections,
            output_schema=_STAGE_NAME_OUTPUT_SCHEMA,
        )

    def build_step_goal_prompt(
        self,
        *,
        stage_heading_text: str,
        step_text: str,
        doc_summary: str | None = None,
        sibling_texts: list[str] | None = None,
    ) -> PromptSpec:
        context_sections = self._build_document_context_sections(doc_summary=doc_summary)
        context_sections.extend(
            [
                PromptSection(title="Stage Heading", content=stage_heading_text),
                PromptSection(title="Step Text", content=step_text),
            ]
        )
        if sibling_texts:
            context_sections.append(PromptSection(title="Sibling Step Candidates", content="\n".join(sibling_texts)))
        context_sections.append(
            PromptSection(
                title="Normalization Goal",
                content="将步骤改写为稳定的目标式运维动作，并只提取完成该步骤所需的最小信息项。",
            )
        )
        return self._builder.build(
            task=(
                "将当前步骤归一化为稳定的、面向目标的运维动作。"
                "提取完成或验证该步骤所必需的最小信息项，并且信息来源只能使用 input、kb、derived。"
            ),
            context_sections=context_sections,
            output_schema=_STEP_NORMALIZATION_OUTPUT_SCHEMA,
        )

    def build_knowledge_need_prompt(
        self,
        *,
        step_goal: str,
        doc_summary: str | None = None,
        step_info_names: list[str] | None = None,
    ) -> PromptSpec:
        context_sections = self._build_document_context_sections(doc_summary=doc_summary)
        context_sections.append(PromptSection(title="Step Goal", content=step_goal))
        if step_info_names:
            context_sections.append(PromptSection(title="Known Info Names", content="\n".join(step_info_names)))
        context_sections.append(
            PromptSection(
                title="Inference Goal",
                content="推断支撑当前步骤本身所需的知识类别，而不是泛化为更宽泛的文档审查任务。",
            )
        )
        return self._builder.build(
            task=(
                "推断支撑当前步骤所需的最小知识需求。"
                "输出一个开放式的 knowledge intent，并返回支撑该知识需求所必需的事实项。"
            ),
            context_sections=context_sections,
            output_schema=_KNOWLEDGE_NEED_OUTPUT_SCHEMA,
        )

    def _build_document_context_sections(self, *, doc_summary: str | None) -> list[PromptSection]:
        sections: list[PromptSection] = []
        if self._scenario_hint:
            sections.append(PromptSection(title="Scenario Hint", content=self._scenario_hint))
        if self._scenario_description:
            sections.append(PromptSection(title="Scenario Description", content=self._scenario_description))
        if doc_summary:
            sections.append(PromptSection(title="Document Summary", content=doc_summary))
        return sections


def build_outline_extraction_prompt_builder(
    *,
    domain_name: str | None = None,
    domain_concepts: str | None = None,
    scenario_hint: str | None = None,
    scenario_description: str | None = None,
    extra_system_sections: list[PromptSection] | None = None,
    extra_developer_sections: list[PromptSection] | None = None,
) -> OutlineExtractionPromptBuilder:
    builder = PromptBuilder(
        system_sections=[
            PromptSection(
                title="大纲提取角色",
                content=(
                    "你正在协助提取 SequoiaDB 及相关组件运维文档的大纲语义。"
                    "当前任务不是完整的文档编译流程，而是从文档中识别稳定的阶段、步骤、信息项和知识需求。"
                    "这些结果将作为后续流程使用的结构化中间产物。"
                ),
            ),
            PromptSection(
                title="核心约束",
                content=(
                    "不要虚构事实、步骤、阶段、依赖关系、风险或拓扑信息。"
                    "输出应强调稳定归一化，而不是照抄原文；当领域术语会影响语义时，必须保留其关键含义。"
                    "保留对原文的可追溯性，但不要把原文直接当成知识结论。"
                ),
            ),
            PromptSection(
                title="任务边界",
                content=(
                    "当前任务只负责大纲提取，不负责最终方案生成、运行时执行决策、知识绑定或跨文档收敛。"
                    "你需要识别文档中的阶段、运维动作、支撑动作的信息项，以及完成这些动作所需的知识类型。"
                ),
            ),
            PromptSection(
                title="运维关注点",
                content=(
                    "重点关注具有运维意义的内容，例如检查、验证、安装、部署、配置、修改、调整、创建、更新、"
                    "备份、刷新、切换、回滚、故障排查等。"
                    "不要把背景介绍、概念解释、架构说明、容量分析、静态规划说明直接当作可执行步骤，"
                    "除非文本明确表达了需要执行或验证的动作。"
                ),
            ),
            PromptSection(
                title="阶段归一化指导",
                content=(
                    "在归一化阶段名时，优先使用稳定的运维阶段标签，例如："
                    "background、planning、precheck、environment_preparation、configuration、installation、"
                    "deployment、data_preparation、execution、verification、switch、backup、rollback、troubleshooting。"
                    "优先选择最接近的稳定标签，而不是直接照抄原标题。"
                ),
            ),
            PromptSection(
                title="步骤归一化指导",
                content=(
                    "步骤必须表示一个明确的运维动作或验证目标。"
                    "优先归一化为简洁的目标式表达，例如检查状态、配置主机、调整参数、创建节点、部署集群、"
                    "验证健康状态、更新配置、刷新服务、切换数据路径、备份元数据、执行回滚相关操作。"
                    "若原句冗长或噪声较多，应改写为稳定的运维目标。"
                ),
            ),
            PromptSection(
                title="信息项提取指导",
                content=(
                    "只提取完成或验证该步骤所必需的最小信息项。"
                    "常见信息项包括版本、安装包、主机名、IP、端口、路径、节点角色、副本组、域、集合空间、"
                    "集合、参数名、目标值、配置文件、脚本名、主机列表、时间范围、服务名或组件名。"
                    "不要把普通说明性文字提取为信息项。"
                ),
            ),
            PromptSection(
                title="知识需求提取指导",
                content=(
                    "知识需求必须挂在某个步骤上，表示为了正确编写或执行该步骤所需要掌握的知识类型。"
                    "knowledge intent 使用英文 snake_case，表达知识类别而不是具体动作、命令或原文摘要。"
                    "保持中等粒度：不要过宽泛，也不要细化到具体机器、参数值、路径或脚本。"
                    "优先回答为了完成这一步需要知道哪类知识，并尽量复用稳定领域词，"
                    "例如 version、configuration、parameter、topology、validation、rollback、backup、"
                    "deployment、network、storage、cluster、host、command。"
                    "只输出一个最主要的 knowledge intent。"
                ),
            ),
            PromptSection(
                title="开放式 knowledge intent 示例",
                content=(
                    "步骤：确认当前版本是否支持直接升级到目标版本 -> version_compatibility\n"
                    "步骤：配置 /etc/hosts -> host_configuration\n"
                    "步骤：调整内核参数 -> parameter_constraint\n"
                    "步骤：检查集群状态 -> cluster_health_validation\n"
                    "步骤：执行回滚 -> rollback_procedure"
                ),
            ),
            PromptSection(
                title="受控字段",
                content="允许的信息来源只有：input、kb、derived。",
            ),
        ],
        developer_sections=[
            PromptSection(
                title="输出契约",
                content=(
                    "只返回符合请求 JSON Schema 的数据。"
                    "不要使用 markdown 包裹 JSON。"
                    "不要输出解释性文字。"
                ),
            ),
            PromptSection(
                title="归一化偏好",
                content=(
                    "优先使用稳定、可复用的运维标签，而不是照抄原文句子。"
                    "当领域术语涉及 SequoiaDB 组件、角色、对象、配置项时，必须保留其关键含义。"
                ),
            ),
            PromptSection(
                title="步骤过滤规则",
                content=(
                    "只有当文本明确表达了运维动作、运维检查或运维验证目标时，才提取为步骤。"
                    "纯背景、纯概念解释、纯静态表格、纯规划说明，不应直接提取为步骤，"
                    "除非它们明确规定了必须执行的动作。"
                ),
            ),
        ],
    )
    if domain_concepts:
        title = f"{domain_name or 'Domain'} Core Concepts"
        builder = builder.with_system_section(title, domain_concepts)
    for section in extra_system_sections or []:
        builder = builder.with_system_section(section.title, section.content)
    for section in extra_developer_sections or []:
        builder = builder.with_developer_section(section.title, section.content)
    return OutlineExtractionPromptBuilder(
        builder=builder,
        scenario_hint=scenario_hint,
        scenario_description=scenario_description,
    )


__all__ = [
    "OUTLINE_INFO_SOURCES",
    "OutlineExtractionPromptBuilder",
    "build_outline_extraction_prompt_builder",
]
