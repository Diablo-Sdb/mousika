from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib import request as urllib_request

from mousika.config import ProviderConfig

from .auth import OpenAICodexAuthError, get_openai_codex_token, login_openai_codex
from .base import LLMGenerateRequest, LLMGenerationResult
from .converters import build_codex_payload
from .parsing import parse_codex_response, parse_sse


@dataclass(slots=True)
class OpenAICodexSettings:
    model: str | None = None
    base_url: str = "https://chatgpt.com/backend-api/codex/responses"
    timeout_seconds: float = 60.0
    stream: bool = True
    include_reasoning: bool = True
    verbosity: str = "medium"


class OpenAICodexProvider:
    def __init__(
        self,
        *,
        settings: OpenAICodexSettings | None = None,
        token_getter: Any | None = None,
        urlopen: Any | None = None,
    ) -> None:
        self.settings = settings or OpenAICodexSettings()
        self._token_getter = token_getter or get_openai_codex_token
        self._urlopen = urlopen or urllib_request.urlopen

    @classmethod
    def from_env(
        cls,
        *,
        provider_config: ProviderConfig | None = None,
        token_getter: Any | None = None,
        urlopen: Any | None = None,
    ) -> OpenAICodexProvider:
        provider_config = provider_config or ProviderConfig()
        model = os.getenv("OPENAI_CODEX_DEFAULT_MODEL", provider_config.model or "")
        base_url = os.getenv(
            "OPENAI_CODEX_BASE_URL",
            provider_config.base_url or "https://chatgpt.com/backend-api/codex/responses",
        )
        timeout_raw = os.getenv(
            "OPENAI_CODEX_TIMEOUT_SECONDS",
            str(provider_config.timeout_seconds) if provider_config.timeout_seconds is not None else "",
        )
        timeout_seconds = float(timeout_raw) if timeout_raw else 60.0
        return cls(
            settings=OpenAICodexSettings(
                model=model or None,
                base_url=base_url,
                timeout_seconds=timeout_seconds,
            ),
            token_getter=token_getter,
            urlopen=urlopen,
        )

    def close(self) -> None:
        return None

    def login(self, *, print_fn: Any | None = None, prompt_fn: Any | None = None) -> Any:
        return login_openai_codex(print_fn=print_fn, prompt_fn=prompt_fn)

    def generate(self, request: LLMGenerateRequest) -> LLMGenerationResult:
        try:
            configured_model = request.model or self.settings.model
            if not configured_model:
                return LLMGenerationResult(
                    finish_reason="error",
                    error_kind="config",
                    error_message=(
                        "No model configured. Set provider.model in mousika.toml "
                        "or OPENAI_CODEX_DEFAULT_MODEL."
                    ),
                )
            token = self._token_getter()
            payload, unsupported_fields = build_codex_payload(
                request,
                default_model=configured_model,
                stream=self.settings.stream,
                include_reasoning=self.settings.include_reasoning,
                verbosity=self.settings.verbosity,
            )
            req = urllib_request.Request(
                self.settings.base_url,
                data=json.dumps(payload).encode("utf-8"),
                headers=self._build_headers(token),
                method="POST",
            )
            with self._urlopen(req, timeout=self.settings.timeout_seconds) as response:
                content_type = response.headers.get("Content-Type", "")
                raw_text = response.read().decode("utf-8")
            raw_result: Any
            if _is_sse_response(content_type, raw_text):
                raw_result = parse_sse(raw_text)
            else:
                raw_result = json.loads(raw_text)
            parsed = parse_codex_response(raw_result, output_schema=request.output_schema)
            return LLMGenerationResult(
                text=parsed.text,
                items=list(raw_result.get("output", []) or []) if isinstance(raw_result, dict) else [],
                tool_calls=[
                    {
                        "id": tool_call.id,
                        "type": tool_call.type,
                        "name": tool_call.name,
                        "arguments": tool_call.arguments,
                        "raw_arguments": tool_call.raw_arguments,
                        "status": tool_call.status,
                    }
                    for tool_call in parsed.tool_calls
                ],
                usage=parsed.usage,
                raw_result={
                    "response": parsed.raw_response,
                    "structured_output": parsed.structured_output,
                    "structured_output_error": parsed.structured_output_error,
                    "unsupported_request_fields": unsupported_fields,
                },
                finish_reason=parsed.finish_reason,
                structured_output=parsed.structured_output,
                structured_output_error=parsed.structured_output_error,
                unsupported_request_fields=unsupported_fields,
                error_kind="unsupported_request_fields" if unsupported_fields else None,
                error_message=(
                    "Ignored unsupported provider request fields: " + ", ".join(unsupported_fields)
                    if unsupported_fields
                    else parsed.structured_output_error
                ),
            )
        except Exception as exc:
            return self._handle_error(exc)

    def _build_headers(self, token: Any) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {getattr(token, 'access', '')}",
            "Content-Type": "application/json",
            "OpenAI-Beta": "responses=experimental",
            "Accept": "text/event-stream" if self.settings.stream else "application/json",
        }
        account_id = getattr(token, "account_id", None)
        if account_id:
            headers["chatgpt-account-id"] = str(account_id)
        return headers

    def _build_payload(self, request: LLMGenerateRequest) -> dict[str, Any]:
        payload, _unsupported_fields = build_codex_payload(
            request,
            default_model=self.settings.model,
            stream=self.settings.stream,
            include_reasoning=self.settings.include_reasoning,
            verbosity=self.settings.verbosity,
        )
        return payload

    def _to_generation_result(self, raw_result: Any) -> LLMGenerationResult:
        parsed = parse_codex_response(raw_result)
        return LLMGenerationResult(
            text=parsed.text,
            items=list(raw_result.get("output", []) or []) if isinstance(raw_result, dict) else [],
            tool_calls=[
                {
                    "id": tool_call.id,
                    "type": tool_call.type,
                    "name": tool_call.name,
                    "arguments": tool_call.arguments,
                    "raw_arguments": tool_call.raw_arguments,
                    "status": tool_call.status,
                }
                for tool_call in parsed.tool_calls
            ],
            usage=parsed.usage,
            raw_result=parsed.raw_response,
            finish_reason=parsed.finish_reason,
        )

    def _parse_sse(self, raw_text: str) -> dict[str, Any]:
        return parse_sse(raw_text)

    def _extract_tool_calls(self, output_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "id": tool_call.id,
                "type": tool_call.type,
                "name": tool_call.name,
                "arguments": tool_call.arguments,
                "raw_arguments": tool_call.raw_arguments,
                "status": tool_call.status,
            }
            for tool_call in parse_codex_response({"output": output_items}).tool_calls
        ]

    def _normalize_finish_reason(self, raw_result: dict[str, Any], tool_calls: list[dict[str, Any]]) -> str:
        return parse_codex_response(raw_result).finish_reason or "completed"

    @staticmethod
    def _handle_error(exc: Exception) -> LLMGenerationResult:
        if isinstance(exc, OpenAICodexAuthError):
            return LLMGenerationResult(
                finish_reason="error",
                error_kind="auth",
                error_message=str(exc),
            )

        if isinstance(exc, HTTPError):
            raw_text = _read_http_error_body(exc)
            error_type, error_code = _extract_error_type_and_code(raw_text)
            return LLMGenerationResult(
                finish_reason="error",
                error_kind="http",
                error_message=_friendly_http_error_message(exc.code, raw_text),
                error_status_code=exc.code,
                error_type=error_type,
                error_code=error_code,
                error_retry_after_s=_extract_retry_after_seconds(exc.headers),
                error_should_retry=_extract_should_retry(exc.headers),
            )

        if isinstance(exc, URLError):
            return LLMGenerationResult(
                finish_reason="error",
                error_kind="connection",
                error_message=str(exc.reason if getattr(exc, "reason", None) else exc),
            )

        if isinstance(exc, TimeoutError):
            return LLMGenerationResult(
                finish_reason="error",
                error_kind="timeout",
                error_message=str(exc),
            )

        if isinstance(exc, json.JSONDecodeError):
            return LLMGenerationResult(
                finish_reason="error",
                error_kind="parse",
                error_message=f"Failed to parse OpenAI Codex response JSON: {exc}",
            )

        return LLMGenerationResult(
            finish_reason="error",
            error_kind="unknown",
            error_message=str(exc),
        )


def _read_http_error_body(exc: HTTPError) -> str:
    if getattr(exc, "fp", None) is None:
        return ""
    try:
        return exc.read().decode("utf-8", "ignore")
    except Exception:
        return ""


def _is_sse_response(content_type: str, raw_text: str) -> bool:
    if "text/event-stream" in content_type.lower():
        return True
    stripped = raw_text.lstrip()
    return stripped.startswith("data:") or stripped.startswith("event:")


def _extract_error_type_and_code(raw_text: str) -> tuple[str | None, str | None]:
    if not raw_text:
        return None, None
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError:
        return None, None
    if not isinstance(payload, dict):
        return None, None
    error_obj = payload.get("error")
    if not isinstance(error_obj, dict):
        return None, None
    error_type = error_obj.get("type")
    error_code = error_obj.get("code")
    return (
        str(error_type) if error_type is not None else None,
        str(error_code) if error_code is not None else None,
    )


def _friendly_http_error_message(status_code: int, raw_text: str) -> str:
    if status_code == 429:
        return "ChatGPT usage quota exceeded or rate limit triggered. Please try again later."
    if raw_text:
        return f"HTTP {status_code}: {raw_text}"
    return f"HTTP {status_code}"


def _extract_retry_after_seconds(headers: Any) -> float | None:
    if not headers:
        return None
    retry_after_ms = headers.get("retry-after-ms") if hasattr(headers, "get") else None
    if retry_after_ms is not None:
        try:
            return float(retry_after_ms) / 1000.0
        except (TypeError, ValueError):
            return None
    retry_after = headers.get("retry-after") if hasattr(headers, "get") else None
    if retry_after is not None:
        try:
            return float(retry_after)
        except (TypeError, ValueError):
            return None
    return None


def _extract_should_retry(headers: Any) -> bool | None:
    if not headers or not hasattr(headers, "get"):
        return None
    raw_value = headers.get("x-should-retry")
    if raw_value is None:
        return None
    normalized = str(raw_value).strip().lower()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    return None
