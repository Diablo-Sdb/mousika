from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class PromptSection:
    title: str
    content: str

    def render(self) -> str:
        return f"## {self.title}\n{self.content.strip()}"


@dataclass(slots=True)
class PromptSpec:
    prompt: str
    instructions: str | None = None
    output_schema: dict[str, Any] | None = None


class PromptBuilder:
    def __init__(
        self,
        *,
        system_sections: list[PromptSection] | None = None,
        developer_sections: list[PromptSection] | None = None,
    ) -> None:
        self._system_sections = list(system_sections or [])
        self._developer_sections = list(developer_sections or [])

    def with_system_section(self, title: str, content: str) -> PromptBuilder:
        return PromptBuilder(
            system_sections=[*self._system_sections, PromptSection(title=title, content=content)],
            developer_sections=self._developer_sections,
        )

    def with_developer_section(self, title: str, content: str) -> PromptBuilder:
        return PromptBuilder(
            system_sections=self._system_sections,
            developer_sections=[*self._developer_sections, PromptSection(title=title, content=content)],
        )

    def build(
        self,
        *,
        task: str,
        context_sections: list[PromptSection] | None = None,
        output_schema: dict[str, Any] | None = None,
    ) -> PromptSpec:
        task_section = PromptSection(title="Task", content=task)
        prompt_sections = [task_section, *(context_sections or [])]
        instructions = _render_sections([
            *self._system_sections,
            *self._developer_sections,
        ])
        return PromptSpec(
            prompt=_render_sections(prompt_sections),
            instructions=instructions or None,
            output_schema=output_schema,
        )

def _render_sections(sections: list[PromptSection]) -> str:
    return "\n\n".join(section.render() for section in sections if section.content.strip())


__all__ = [
    "PromptBuilder",
    "PromptSection",
    "PromptSpec",
]
