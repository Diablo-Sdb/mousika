from __future__ import annotations

import json
from typing import Any

from .models import CodexProviderResponse, CodexToolCall


def parse_codex_response(raw_result: Any, *, output_schema: Any | None = None) -> CodexProviderResponse:
    if not isinstance(raw_result, dict):
        return CodexProviderResponse(raw_response=raw_result)
    output_items = list(raw_result.get("output", []) or [])
    text = _extract_response_text(raw_result, output_items=output_items)
    parsed_candidate = _extract_structured_output_candidate(raw_result, output_items=output_items)
    tool_calls = extract_tool_calls(output_items)
    usage_raw = raw_result.get("usage") or {}
    usage = {
        "input_tokens": int(usage_raw.get("input_tokens", 0) or 0),
        "output_tokens": int(usage_raw.get("output_tokens", 0) or 0),
        "total_tokens": int(usage_raw.get("total_tokens", 0) or 0),
    }
    structured_output, structured_output_error = parse_structured_output(
        text,
        output_schema=output_schema,
        parsed_candidate=parsed_candidate,
    )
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
    output_text_done: str | None = None
    output_parsed: Any = None
    for event in _iter_sse_events(raw_text):
        event_type = event.get("type")
        if event_type == "response.output_text.delta":
            delta = event.get("delta") or ""
            output_text_parts.append(str(delta))
        elif event_type == "response.output_text.done":
            text = event.get("text")
            if text:
                output_text_done = str(text)
        elif event_type == "response.output_item.done":
            item = event.get("item") or {}
            if isinstance(item, dict):
                output_items.append(item)
        elif event_type == "response.completed":
            response = event.get("response") or {}
            status = str(response.get("status") or status)
            if not output_items:
                output_items = list(response.get("output", []) or [])
            output_parsed = response.get("output_parsed")
            return {
                "status": status,
                "output_text": "".join(output_text_parts) or output_text_done or response.get("output_text"),
                "output": output_items,
                "output_parsed": output_parsed,
                "usage": response.get("usage") or {},
            }
    return {
        "status": status,
        "output_text": "".join(output_text_parts) or output_text_done or None,
        "output": output_items,
        "output_parsed": output_parsed,
        "usage": {},
    }


def _iter_sse_events(raw_text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    data_lines: list[str] = []
    saw_sse_prefix = False

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            if data_lines:
                event = _parse_sse_data_block(data_lines)
                if event is not None:
                    events.append(event)
                data_lines = []
            continue
        if line.startswith("event:"):
            saw_sse_prefix = True
            continue
        if line.startswith("data:"):
            saw_sse_prefix = True
            data_lines.append(line[5:].strip())
            continue

    if data_lines:
        event = _parse_sse_data_block(data_lines)
        if event is not None:
            events.append(event)

    if not saw_sse_prefix:
        return []
    return events


def _parse_sse_data_block(data_lines: list[str]) -> dict[str, Any] | None:
    data = "\n".join(data_lines).strip()
    if not data or data == "[DONE]":
        return None
    return json.loads(data)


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


def parse_structured_output(
    text: str | None,
    *,
    output_schema: Any | None,
    parsed_candidate: Any | None = None,
) -> tuple[Any | None, str | None]:
    if output_schema is None:
        return None, None
    if parsed_candidate is not None:
        if _matches_top_level_schema(parsed_candidate, output_schema):
            return parsed_candidate, None
        return None, "Structured output requested but response did not match the expected top-level schema type."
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


def _extract_response_text(raw_result: dict[str, Any], *, output_items: list[dict[str, Any]]) -> str | None:
    text = raw_result.get("output_text")
    if text:
        return str(text)
    parts: list[str] = []
    for item in output_items:
        if item.get("type") != "message":
            continue
        for content in item.get("content", []) or []:
            if content.get("type") == "output_text" and content.get("text"):
                parts.append(str(content["text"]))
    return "".join(parts) or None


def _extract_structured_output_candidate(raw_result: dict[str, Any], *, output_items: list[dict[str, Any]]) -> Any | None:
    if "output_parsed" in raw_result:
        return raw_result.get("output_parsed")
    for item in output_items:
        if "parsed" in item:
            return item.get("parsed")
        if "json" in item:
            return item.get("json")
        for content in item.get("content", []) or []:
            if "parsed" in content:
                return content.get("parsed")
            if "json" in content:
                return content.get("json")
    return None
