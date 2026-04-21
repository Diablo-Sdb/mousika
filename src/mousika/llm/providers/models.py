from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class CodexToolCall:
    id: str | None
    name: str | None
    arguments: Any = None
    raw_arguments: Any = None
    type: str = "function_call"
    status: str | None = None


@dataclass(slots=True)
class CodexProviderResponse:
    text: str | None = None
    finish_reason: str | None = None
    tool_calls: list[CodexToolCall] = field(default_factory=list)
    usage: dict[str, int] | None = None
    raw_response: Any = None
    structured_output: Any = None
    structured_output_error: str | None = None
    unsupported_request_fields: list[str] = field(default_factory=list)
