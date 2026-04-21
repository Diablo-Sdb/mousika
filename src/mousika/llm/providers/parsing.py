from __future__ import annotations

import json
from typing import Any

from .models import CodexProviderResponse, CodexToolCall


def parse_codex_response(raw_result: Any, *, output_schema: Any | None = None) -> CodexProviderResponse:
    if not isinstance(raw_result, dict):
        return CodexProviderResponse(raw_response=raw_result)
    text = raw_result.get("output_text")
    if not text:
        parts: list[str] = []
        for item in raw_result.get("output", []) or []:
            if item.get("type") == "message":
                for content in item.get("content", []) or []:
                    if content.get("type") == "output_text" and content.get("text"):
                        parts.append(str(content["text"]))
        text = "".join(parts) or None
    output_items = list(raw_result.get("output", []) or [])
    tool_calls = extract_tool_calls(output_items)
    usage_raw = raw_result.get("usage") or {}
    usage = {
        "input_tokens": int(usage_raw.get("input_tokens", 0) or 0),
        "output_tokens": int(usage_raw.get("output_tokens", 0) or 0),
        "total_tokens": int(usage_raw.get("total_tokens", 0) or 0),
    }
    structured_output, structured_output_error = parse_structured_output(text, output_schema=output_schema)
    return CodexProviderResponse(
        text=text,
        finish_reason=normalize_finish_reason(raw_result, tool_calls),
        tool_calls=tool_calls,
        usage=usage,
        raw_response=raw_result,
        structured_output=structured_output,
        structured_output_error=structured_output_error,
    )


def parse_sse(raw_text: str) -> dict[str, Any]:
    output_text_parts: list[str] = []
    output_items: list[dict[str, Any]] = []
    status = "completed"
    for block in raw_text.split("\n\n"):
        lines = [line[5:].strip() for line in block.splitlines() if line.startswith("data:")]
        if not lines:
            continue
        data = "\n".join(lines).strip()
        if not data or data == "[DONE]":
            continue
        event = json.loads(data)
        event_type = event.get("type")
        if event_type == "response.output_text.delta":
            delta = event.get("delta") or ""
            output_text_parts.append(str(delta))
        elif event_type == "response.output_item.done":
            item = event.get("item") or {}
            if isinstance(item, dict):
                output_items.append(item)
        elif event_type == "response.completed":
            response = event.get("response") or {}
            status = str(response.get("status") or status)
            if not output_items:
                output_items = list(response.get("output", []) or [])
            return {
                "status": status,
                "output_text": "".join(output_text_parts) or response.get("output_text"),
                "output": output_items,
                "usage": response.get("usage") or {},
            }
    return {
        "status": status,
        "output_text": "".join(output_text_parts) or None,
        "output": output_items,
        "usage": {},
    }


def extract_tool_calls(output_items: list[dict[str, Any]]) -> list[CodexToolCall]:
    tool_calls: list[CodexToolCall] = []
    for item in output_items:
        item_type = item.get("type")
        if item_type not in {"function_call", "custom_tool_call"}:
            continue
        arguments = item.get("arguments")
        parsed_arguments = arguments
        if isinstance(arguments, str):
            try:
                parsed_arguments = json.loads(arguments)
            except json.JSONDecodeError:
                parsed_arguments = arguments
        tool_calls.append(
            CodexToolCall(
                id=(str(item.get("call_id") or item.get("id")) if (item.get("call_id") or item.get("id")) is not None else None),
                type=str(item_type),
                name=(str(item.get("name")) if item.get("name") is not None else None),
                arguments=parsed_arguments,
                raw_arguments=arguments,
                status=(str(item.get("status")) if item.get("status") is not None else None),
            )
        )
    return tool_calls


def normalize_finish_reason(raw_result: dict[str, Any], tool_calls: list[CodexToolCall]) -> str:
    raw_finish_reason = raw_result.get("finish_reason")
    if raw_finish_reason:
        return str(raw_finish_reason)
    status = str(raw_result.get("status") or "completed")
    if tool_calls:
        return "tool_calls"
    if status in {"completed", "succeeded"}:
        return "stop"
    if status in {"max_output_tokens", "incomplete"}:
        return "length"
    if status in {"failed", "error", "cancelled"}:
        return "error"
    return status


def parse_structured_output(text: str | None, *, output_schema: Any | None) -> tuple[Any | None, str | None]:
    if output_schema is None:
        return None, None
    if not text:
        return None, "Structured output requested but model returned empty text."
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"Structured output requested but model did not return valid JSON: {exc}"
    if not _matches_top_level_schema(parsed, output_schema):
        return None, "Structured output requested but response did not match the expected top-level schema type."
    return parsed, None


def _matches_top_level_schema(value: Any, schema: Any) -> bool:
    if not isinstance(schema, dict):
        return True
    expected_type = schema.get("type")
    if expected_type == "object":
        return isinstance(value, dict)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "boolean":
        return isinstance(value, bool)
    return True
