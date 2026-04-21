from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(slots=True)
class LLMGenerationResult:
    session_id: str | None = None
    text: str | None = None
    items: list[Any] = field(default_factory=list)
    tool_calls: list[Any] = field(default_factory=list)
    usage: Any | None = None
    raw_result: Any = None
    finish_reason: str | None = None
    structured_output: Any = None
    structured_output_error: str | None = None
    unsupported_request_fields: list[str] = field(default_factory=list)
    error_kind: str | None = None
    error_message: str | None = None
    error_status_code: int | None = None
    error_type: str | None = None
    error_code: str | None = None
    error_retry_after_s: float | None = None
    error_should_retry: bool | None = None


@dataclass(slots=True)
class LLMGenerateRequest:
    prompt: str
    model: str | None = None
    reasoning_effort: str | None = None
    system_prompt: str | None = None
    developer_prompt: str | None = None
    tools: list[Any] = field(default_factory=list)
    skills: list[Any] = field(default_factory=list)
    output_schema: Any | None = None
    summary: str | None = None
    cwd: str | None = None
    extra_options: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    def generate(self, request: LLMGenerateRequest) -> LLMGenerationResult:
        ...

    def close(self) -> None:
        ...
