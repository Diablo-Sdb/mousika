from __future__ import annotations

from typing import Any

from .base import LLMGenerateRequest

_SUPPORTED_EXTRA_OPTIONS = {
    "conversation",
    "tool_choice",
    "output_schema_name",
}

_KNOWN_UNSUPPORTED_REQUEST_FIELDS = {
    "skills": lambda request: bool(request.skills),
    "summary": lambda request: request.summary is not None,
    "cwd": lambda request: request.cwd is not None,
    "model_provider": lambda request: request.extra_options.get("model_provider") is not None,
    "sandbox": lambda request: request.extra_options.get("sandbox") is not None,
    "sandbox_policy": lambda request: request.extra_options.get("sandbox_policy") is not None,
    "service_tier": lambda request: request.extra_options.get("service_tier") is not None,
    "session_config": lambda request: request.extra_options.get("config") is not None,
}


def build_codex_payload(
    request: LLMGenerateRequest,
    *,
    default_model: str | None,
    stream: bool,
    include_reasoning: bool,
    verbosity: str,
) -> tuple[dict[str, Any], list[str]]:
    payload: dict[str, Any] = {
        "model": request.model or default_model,
        "store": False,
        "stream": stream,
        "input": [
            {
                "role": "user",
                "content": [{"type": "input_text", "text": request.prompt}],
            }
        ],
        "text": {"verbosity": verbosity},
        "parallel_tool_calls": True,
    }
    if request.system_prompt:
        payload["instructions"] = request.system_prompt
    if request.developer_prompt:
        payload["conversation"] = request.extra_options.get("conversation", "none")
        payload["metadata"] = {"developer_prompt": request.developer_prompt}
    if request.reasoning_effort:
        payload["reasoning"] = {"effort": request.reasoning_effort}
    if include_reasoning:
        payload["include"] = ["reasoning.encrypted_content"]
    if request.tools:
        payload["tools"] = list(request.tools)
        payload["tool_choice"] = request.extra_options.get("tool_choice", "auto")
    if request.output_schema is not None:
        payload["text"] = {
            **payload["text"],
            "format": {
                "type": "json_schema",
                "name": request.extra_options.get("output_schema_name", "structured_output"),
                "schema": request.output_schema,
            },
        }
    unsupported_fields = _collect_unsupported_fields(request)
    return {key: value for key, value in payload.items() if value is not None}, unsupported_fields


def _collect_unsupported_fields(request: LLMGenerateRequest) -> list[str]:
    unsupported = [
        name for name, checker in _KNOWN_UNSUPPORTED_REQUEST_FIELDS.items() if checker(request)
    ]
    for key in request.extra_options:
        if key not in _SUPPORTED_EXTRA_OPTIONS and key not in {"config", "model_provider", "sandbox", "sandbox_policy", "service_tier"}:
            if key not in unsupported:
                unsupported.append(key)
    return unsupported
