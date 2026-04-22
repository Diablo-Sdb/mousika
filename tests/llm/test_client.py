from __future__ import annotations

import io
import builtins
import os
import json
import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from mousika.llm import (
    LLMClient,
    LLMGenerateRequest,
    LLMGenerationResult,
    OpenAICodexAuthError,
    OpenAICodexProvider,
    OpenAICodexSettings,
    get_openai_codex_token,
    login_openai_codex,
)


class FakeProvider:
    def __init__(self, result: LLMGenerationResult | None = None) -> None:
        self.result = result or LLMGenerationResult(text="ok")
        self.last_request: LLMGenerateRequest | None = None
        self.closed = False

    def generate(self, request: LLMGenerateRequest) -> LLMGenerationResult:
        self.last_request = request
        return self.result

    def close(self) -> None:
        self.closed = True


class FakeHTTPResponse:
    def __init__(self, body: str, content_type: str = "application/json") -> None:
        self._body = body.encode("utf-8")
        self.headers = {"Content-Type": content_type}

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> FakeHTTPResponse:
        return self

    def __exit__(self, _exc_type: object, _exc: object, _tb: object) -> None:
        return None


class LLMClientTestCase(unittest.TestCase):
    def test_generate_delegates_to_provider_with_structured_request(self) -> None:
        provider = FakeProvider(
            LLMGenerationResult(
                session_id="session_123",
                text="print('hello')",
                items=[{"type": "message"}],
                usage={"total_tokens": 18},
            )
        )
        client = LLMClient(
            provider=provider,
            model="gpt-5.4",
            reasoning_effort="high",
            session_config={"model_reasoning_effort": "high"},
        )

        result = client.generate("write hello world")

        self.assertIsInstance(result, LLMGenerationResult)
        self.assertEqual(result.session_id, "session_123")
        self.assertEqual(result.text, "print('hello')")
        self.assertEqual(result.items, [{"type": "message"}])
        self.assertIsNotNone(provider.last_request)
        assert provider.last_request is not None
        self.assertEqual(provider.last_request.prompt, "write hello world")
        self.assertEqual(provider.last_request.model, "gpt-5.4")
        self.assertEqual(provider.last_request.reasoning_effort, "high")
        self.assertEqual(provider.last_request.extra_options["config"], {"model_reasoning_effort": "high"})

    def test_generate_preserves_instructions_tools_and_skills(self) -> None:
        provider = FakeProvider()
        client = LLMClient(
            provider=provider,
            model="gpt-5.4",
            instructions="custom instructions",
            tools=[{"type": "function", "name": "lookup"}],
            skills=["python", "shell"],
        )

        client.generate("solve task")

        assert provider.last_request is not None
        self.assertEqual(provider.last_request.instructions, "custom instructions")
        self.assertEqual(provider.last_request.tools, [{"type": "function", "name": "lookup"}])
        self.assertEqual(provider.last_request.skills, ["python", "shell"])

    def test_generate_uses_constructor_fixed_options(self) -> None:
        provider = FakeProvider()
        client = LLMClient(
            provider=provider,
            model="gpt-5.4",
            cwd="D:\\src\\mousika",
            session_config={"model_reasoning_effort": "medium"},
            sandbox="workspace-write",
            run_options={"approval_policy": "on-request"},
        )

        client.generate("hello")

        assert provider.last_request is not None
        self.assertEqual(provider.last_request.cwd, "D:\\src\\mousika")
        self.assertEqual(provider.last_request.extra_options["sandbox"], "workspace-write")
        self.assertEqual(provider.last_request.extra_options["approval_policy"], "on-request")
        self.assertEqual(provider.last_request.extra_options["config"], {"model_reasoning_effort": "medium"})

    def test_generate_structured_allows_per_call_schema_and_instructions(self) -> None:
        provider = FakeProvider(LLMGenerationResult(session_id="session_456", text="ok"))
        client = LLMClient(
            provider=provider,
            model="gpt-5.4",
            instructions="default instructions",
        )

        result = client.generate_structured(
            "continue",
            instructions="structured instructions",
            output_schema={"type": "object"},
        )

        self.assertEqual(result.session_id, "session_456")
        self.assertEqual(result.text, "ok")
        assert provider.last_request is not None
        self.assertEqual(provider.last_request.output_schema, {"type": "object"})
        self.assertEqual(provider.last_request.instructions, "structured instructions")

    def test_from_env_reads_codex_related_environment(self) -> None:
        provider = FakeProvider(LLMGenerationResult(text="ok"))

        with patch.dict(
            os.environ,
            {
                "OPENAI_CODEX_CWD": "D:\\src\\mousika",
                "OPENAI_CODEX_DEFAULT_MODEL": "gpt-5.4",
                "OPENAI_CODEX_REASONING_EFFORT": "low",
            },
            clear=False,
        ):
            client = LLMClient.from_env(provider=provider)

        self.assertEqual(client.model, "gpt-5.4")
        self.assertEqual(client.reasoning_effort, "low")
        result = client.generate("hello")
        self.assertEqual(result.text, "ok")
        assert provider.last_request is not None
        self.assertEqual(provider.last_request.model, "gpt-5.4")
        self.assertEqual(provider.last_request.cwd, "D:\\src\\mousika")

    def test_close_is_not_forwarded_for_injected_provider(self) -> None:
        provider = FakeProvider()
        client = LLMClient(provider=provider)

        client.close()

        self.assertFalse(provider.closed)


class OpenAICodexProviderTestCase(unittest.TestCase):
    def test_generate_builds_request_and_parses_json_response(self) -> None:
        calls: list[tuple[object, float]] = []

        def fake_urlopen(req: object, timeout: float):
            calls.append((req, timeout))
            body = json.dumps(
                {
                    "status": "completed",
                    "output_text": "hello from codex",
                    "output": [{"type": "message", "content": [{"type": "output_text", "text": "hello from codex"}]}],
                    "usage": {"input_tokens": 11, "output_tokens": 7, "total_tokens": 18},
                }
            )
            return FakeHTTPResponse(body)

        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4", timeout_seconds=12.0),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=fake_urlopen,
        )

        result = provider.generate(
            LLMGenerateRequest(
                prompt="say hello",
                model="gpt-5.4",
                reasoning_effort="medium",
                instructions="you are helpful",
                tools=[{"type": "function", "name": "lookup"}],
            )
        )

        self.assertEqual(result.text, "hello from codex")
        self.assertEqual(result.usage["total_tokens"], 18)
        self.assertEqual(result.finish_reason, "stop")
        self.assertEqual(len(calls), 1)
        req = calls[0][0]
        timeout = calls[0][1]
        self.assertEqual(timeout, 12.0)
        normalized_headers = {key.lower(): value for key, value in req.header_items()}
        self.assertEqual(normalized_headers["authorization"], "Bearer token-123")
        self.assertEqual(normalized_headers["chatgpt-account-id"], "acct-1")
        self.assertEqual(normalized_headers["accept"], "text/event-stream")
        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(payload["model"], "gpt-5.4")
        self.assertEqual(payload["instructions"], "you are helpful")
        self.assertEqual(payload["reasoning"], {"effort": "medium"})
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertTrue(payload["stream"])

    def test_generate_maps_instructions_output_schema_and_tool_calls(self) -> None:
        captured_payload: dict[str, object] = {}

        def fake_urlopen(req: object, timeout: float):
            captured_payload.update(json.loads(req.data.decode("utf-8")))
            body = json.dumps(
                {
                    "status": "completed",
                    "output": [
                        {
                            "type": "function_call",
                            "id": "fc_1",
                            "call_id": "call_1",
                            "name": "lookup",
                            "arguments": '{"query":"weather"}',
                            "status": "completed",
                        }
                    ],
                    "usage": {"input_tokens": 5, "output_tokens": 3, "total_tokens": 8},
                }
            )
            return FakeHTTPResponse(body)

        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=fake_urlopen,
        )

        result = provider.generate(
            LLMGenerateRequest(
                prompt="find weather",
                instructions="prefer tools",
                output_schema={"type": "object", "properties": {"answer": {"type": "string"}}},
                tools=[{"type": "function", "name": "lookup"}],
                extra_options={"output_schema_name": "answer_payload"},
            )
        )

        self.assertEqual(result.finish_reason, "tool_calls")
        self.assertEqual(
            result.tool_calls,
            [
                {
                    "id": "call_1",
                    "type": "function_call",
                    "name": "lookup",
                    "arguments": {"query": "weather"},
                    "raw_arguments": '{"query":"weather"}',
                    "status": "completed",
                }
            ],
        )
        self.assertEqual(captured_payload["instructions"], "prefer tools")
        self.assertEqual(captured_payload["text"]["format"]["name"], "answer_payload")

    def test_build_payload_includes_output_schema_and_instructions(self) -> None:
        provider = OpenAICodexProvider(settings=OpenAICodexSettings(model="gpt-5.4"), token_getter=lambda: None, urlopen=lambda req, timeout: None)

        payload = provider._build_payload(
            LLMGenerateRequest(
                prompt="hello",
                instructions="be strict",
                output_schema={"type": "object"},
                extra_options={"output_schema_name": "structured"},
            )
        )

        self.assertEqual(payload["instructions"], "be strict")
        self.assertTrue(payload["stream"])
        self.assertEqual(payload["text"]["format"]["type"], "json_schema")
        self.assertEqual(payload["text"]["format"]["name"], "structured")
        self.assertEqual(payload["text"]["format"]["schema"], {"type": "object"})

    def test_generate_parses_structured_output_when_json_matches_schema(self) -> None:
        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: FakeHTTPResponse(
                json.dumps(
                    {
                        "status": "completed",
                        "output_text": '{"answer":"hello"}',
                        "output": [
                            {"type": "message", "content": [{"type": "output_text", "text": '{"answer":"hello"}'}]}
                        ],
                        "usage": {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
                    }
                )
            ),
        )

        result = provider.generate(
            LLMGenerateRequest(prompt="hello", output_schema={"type": "object", "properties": {"answer": {"type": "string"}}})
        )

        self.assertEqual(result.structured_output, {"answer": "hello"})
        self.assertIsNone(result.structured_output_error)

    def test_generate_marks_structured_output_error_when_text_is_not_json(self) -> None:
        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: FakeHTTPResponse(
                json.dumps(
                    {
                        "status": "completed",
                        "output_text": "not-json",
                        "output": [{"type": "message", "content": [{"type": "output_text", "text": "not-json"}]}],
                        "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                    }
                )
            ),
        )

        result = provider.generate(LLMGenerateRequest(prompt="hello", output_schema={"type": "object"}))

        self.assertIsNone(result.structured_output)
        self.assertIn("did not return valid JSON", result.structured_output_error)

    def test_generate_uses_output_parsed_when_structured_text_is_missing(self) -> None:
        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: FakeHTTPResponse(
                json.dumps(
                    {
                        "status": "completed",
                        "output": [],
                        "output_parsed": {"answer": "hello"},
                        "usage": {"input_tokens": 1, "output_tokens": 0, "total_tokens": 1},
                    }
                )
            ),
        )

        result = provider.generate(
            LLMGenerateRequest(prompt="hello", output_schema={"type": "object", "properties": {"answer": {"type": "string"}}})
        )

        self.assertEqual(result.structured_output, {"answer": "hello"})
        self.assertIsNone(result.structured_output_error)

    def test_generate_uses_message_content_parsed_when_text_is_missing(self) -> None:
        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: FakeHTTPResponse(
                json.dumps(
                    {
                        "status": "completed",
                        "output": [
                            {
                                "type": "message",
                                "content": [{"type": "output_text", "parsed": {"answer": "hello"}}],
                            }
                        ],
                        "usage": {"input_tokens": 1, "output_tokens": 0, "total_tokens": 1},
                    }
                )
            ),
        )

        result = provider.generate(
            LLMGenerateRequest(prompt="hello", output_schema={"type": "object", "properties": {"answer": {"type": "string"}}})
        )

        self.assertEqual(result.structured_output, {"answer": "hello"})
        self.assertIsNone(result.structured_output_error)

    def test_generate_tracks_unsupported_request_fields(self) -> None:
        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: FakeHTTPResponse(
                json.dumps(
                    {
                        "status": "completed",
                        "output_text": "hello",
                        "output": [{"type": "message", "content": [{"type": "output_text", "text": "hello"}]}],
                        "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                    }
                )
            ),
        )

        result = provider.generate(
            LLMGenerateRequest(
                prompt="hello",
                skills=["python"],
                summary="brief",
                cwd="D:\\src\\mousika",
                extra_options={"sandbox": "workspace-write", "custom_flag": True},
            )
        )

        self.assertEqual(
            result.unsupported_request_fields,
            ["skills", "summary", "cwd", "sandbox", "custom_flag"],
        )
        self.assertEqual(result.error_kind, "unsupported_request_fields")

    def test_login_uses_existing_token_before_interactive_login(self) -> None:
        provider = OpenAICodexProvider(settings=OpenAICodexSettings())
        fake_module = types.ModuleType("oauth_cli_kit")
        fake_module.get_token = lambda: SimpleNamespace(access="token-123", account_id="acct-1")
        interactive_login = unittest.mock.Mock()
        fake_module.login_oauth_interactive = interactive_login

        with patch.dict(sys.modules, {"oauth_cli_kit": fake_module}):
            token = provider.login()

        self.assertEqual(token.access, "token-123")
        interactive_login.assert_not_called()

    def test_generate_parses_sse_response(self) -> None:
        sse_body = "\n\n".join(
            [
                'data: {"type":"response.output_text.delta","delta":"hello "}',
                'data: {"type":"response.output_text.delta","delta":"world"}',
                'data: {"type":"response.completed","response":{"status":"completed","usage":{"input_tokens":2,"output_tokens":2,"total_tokens":4}}}',
                'data: [DONE]',
            ]
        )

        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4", stream=True),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: FakeHTTPResponse(sse_body, content_type="text/event-stream"),
        )

        result = provider.generate(LLMGenerateRequest(prompt="say hello"))

        self.assertEqual(result.text, "hello world")
        self.assertEqual(result.finish_reason, "stop")

    def test_generate_parses_sse_response_when_content_type_is_incorrect(self) -> None:
        sse_body = "\n\n".join(
            [
                'data: {"type":"response.output_text.delta","delta":"hello "}',
                'data: {"type":"response.output_text.delta","delta":"world"}',
                'data: {"type":"response.completed","response":{"status":"completed","usage":{"input_tokens":2,"output_tokens":2,"total_tokens":4}}}',
                'data: [DONE]',
            ]
        )

        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4", stream=True),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: FakeHTTPResponse(sse_body, content_type="application/json"),
        )

        result = provider.generate(LLMGenerateRequest(prompt="say hello"))

        self.assertEqual(result.text, "hello world")
        self.assertEqual(result.finish_reason, "stop")

    def test_generate_parses_standard_sse_with_event_lines_and_empty_content_type(self) -> None:
        sse_body = "\n".join(
            [
                "event: response.created",
                'data: {"type":"response.created","response":{"status":"in_progress"}}',
                "",
                "event: response.output_text.delta",
                'data: {"type":"response.output_text.delta","delta":"hello "}',
                "",
                "event: response.output_text.delta",
                'data: {"type":"response.output_text.delta","delta":"world"}',
                "",
                "event: response.completed",
                'data: {"type":"response.completed","response":{"status":"completed","usage":{"input_tokens":2,"output_tokens":2,"total_tokens":4}}}',
                "",
                "data: [DONE]",
            ]
        )

        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4", stream=True),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: FakeHTTPResponse(sse_body, content_type=""),
        )

        result = provider.generate(LLMGenerateRequest(prompt="say hello"))

        self.assertEqual(result.text, "hello world")
        self.assertEqual(result.finish_reason, "stop")

    def test_generate_parses_sse_structured_output_from_completed_event(self) -> None:
        sse_body = "\n\n".join(
            [
                'data: {"type":"response.output_text.done","text":"{\\"answer\\":\\"hello\\"}"}',
                'data: {"type":"response.completed","response":{"status":"completed","output_parsed":{"answer":"hello"},"usage":{"input_tokens":1,"output_tokens":2,"total_tokens":3}}}',
                'data: [DONE]',
            ]
        )

        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4", stream=True),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: FakeHTTPResponse(sse_body, content_type="text/event-stream"),
        )

        result = provider.generate(
            LLMGenerateRequest(prompt="say hello", output_schema={"type": "object", "properties": {"answer": {"type": "string"}}})
        )

        self.assertEqual(result.text, '{"answer":"hello"}')
        self.assertEqual(result.structured_output, {"answer": "hello"})
        self.assertIsNone(result.structured_output_error)

    def test_generate_returns_structured_http_error_metadata(self) -> None:
        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: (_ for _ in ()).throw(
                HTTPError(
                    url="https://chatgpt.com/backend-api/codex/responses",
                    code=429,
                    msg="Too Many Requests",
                    hdrs={"retry-after-ms": "250", "x-should-retry": "false"},
                    fp=io.BytesIO(b'{"error":{"type":"rate_limit_exceeded","code":"rate_limit_exceeded"}}'),
                )
            ),
        )

        result = provider.generate(LLMGenerateRequest(prompt="say hello"))

        self.assertEqual(result.finish_reason, "error")
        self.assertEqual(result.error_kind, "http")
        self.assertEqual(result.error_status_code, 429)
        self.assertEqual(result.error_type, "rate_limit_exceeded")
        self.assertEqual(result.error_code, "rate_limit_exceeded")
        self.assertEqual(result.error_retry_after_s, 0.25)
        self.assertFalse(result.error_should_retry)

    def test_generate_returns_structured_auth_error_metadata(self) -> None:
        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: (_ for _ in ()).throw(OpenAICodexAuthError("missing token")),
            urlopen=lambda req, timeout: None,
        )

        result = provider.generate(LLMGenerateRequest(prompt="say hello"))

        self.assertEqual(result.finish_reason, "error")
        self.assertEqual(result.error_kind, "auth")
        self.assertEqual(result.error_message, "missing token")

    def test_generate_returns_connection_error_metadata(self) -> None:
        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: (_ for _ in ()).throw(URLError("connection failed")),
        )

        result = provider.generate(LLMGenerateRequest(prompt="say hello"))

        self.assertEqual(result.finish_reason, "error")
        self.assertEqual(result.error_kind, "connection")

    def test_generate_returns_local_config_error_when_model_missing(self) -> None:
        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model=None),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=lambda req, timeout: (_ for _ in ()).throw(AssertionError("should not call urlopen")),
        )

        result = provider.generate(LLMGenerateRequest(prompt="say hello"))

        self.assertEqual(result.finish_reason, "error")
        self.assertEqual(result.error_kind, "config")
        self.assertIn("No model configured", result.error_message or "")

    def test_default_provider_settings_use_streaming_requests(self) -> None:
        captured_payload: dict[str, object] = {}

        def fake_urlopen(req: object, timeout: float):
            captured_payload.update(json.loads(req.data.decode("utf-8")))
            body = "\n\n".join(
                [
                    'data: {"type":"response.output_text.delta","delta":"hello"}',
                    'data: {"type":"response.completed","response":{"status":"completed","usage":{"input_tokens":1,"output_tokens":1,"total_tokens":2}}}',
                    'data: [DONE]',
                ]
            )
            return FakeHTTPResponse(body, content_type="text/event-stream")

        provider = OpenAICodexProvider(
            settings=OpenAICodexSettings(model="gpt-5.4"),
            token_getter=lambda: SimpleNamespace(access="token-123", account_id="acct-1"),
            urlopen=fake_urlopen,
        )

        result = provider.generate(LLMGenerateRequest(prompt="say hello", instructions="be helpful"))

        self.assertEqual(result.text, "hello")
        self.assertTrue(captured_payload["stream"])


class OpenAICodexAuthLayerTestCase(unittest.TestCase):
    def test_get_openai_codex_token_returns_structured_token(self) -> None:
        fake_module = types.ModuleType("oauth_cli_kit")
        fake_module.get_token = lambda: SimpleNamespace(access="token-123", account_id="acct-1")

        with patch.dict(sys.modules, {"oauth_cli_kit": fake_module}):
            token = get_openai_codex_token()

        self.assertEqual(token.access, "token-123")
        self.assertEqual(token.account_id, "acct-1")

    def test_get_openai_codex_token_raises_auth_error_when_dependency_missing(self) -> None:
        real_import = builtins.__import__

        def fake_import(name: str, globals=None, locals=None, fromlist=(), level: int = 0):
            if name == "oauth_cli_kit":
                raise ImportError("mocked missing dependency")
            return real_import(name, globals, locals, fromlist, level)

        with patch("builtins.__import__", side_effect=fake_import):
            with self.assertRaises(OpenAICodexAuthError):
                get_openai_codex_token()

    def test_login_openai_codex_calls_interactive_login_when_needed(self) -> None:
        fake_module = types.ModuleType("oauth_cli_kit")
        fake_module.get_token = lambda: None
        fake_module.login_oauth_interactive = lambda print_fn=None, prompt_fn=None: SimpleNamespace(
            access="token-456", account_id="acct-2"
        )

        with patch.dict(sys.modules, {"oauth_cli_kit": fake_module}):
            token = login_openai_codex(print_fn=lambda s: None, prompt_fn=lambda s: "")

        self.assertEqual(token.access, "token-456")
        self.assertEqual(token.account_id, "acct-2")


if __name__ == "__main__":
    unittest.main()
