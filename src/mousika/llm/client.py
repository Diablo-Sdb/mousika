from __future__ import annotations

import os
from typing import Any

from mousika.config import ProviderConfig

from .providers import LLMGenerateRequest, LLMGenerationResult, LLMProvider, OpenAICodexProvider

class LLMClient:
    def __init__(
        self,
        *,
        cwd: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
        instructions: str | None = None,
        model_provider: str | None = None,
        sandbox: str | None = None,
        tools: list[Any] | None = None,
        skills: list[Any] | None = None,
        output_schema: Any | None = None,
        sandbox_policy: Any | None = None,
        service_tier: str | None = None,
        summary: str | None = None,
        session_config: dict[str, Any] | None = None,
        session_options: dict[str, Any] | None = None,
        run_options: dict[str, Any] | None = None,
        provider: LLMProvider | None = None,
    ) -> None:
        self._provider = provider or OpenAICodexProvider.from_env()
        self._owns_provider = provider is None
        self.model = model
        self.cwd = cwd
        self.reasoning_effort = reasoning_effort
        self.instructions = instructions
        self.model_provider = model_provider
        self.sandbox = sandbox
        self.tools = list(tools or [])
        self.skills = list(skills or [])
        self.output_schema = output_schema
        self.sandbox_policy = sandbox_policy
        self.service_tier = service_tier
        self.summary = summary
        self.session_config = dict(session_config or {})
        self.session_options = dict(session_options or {})
        self.run_options = dict(run_options or {})

    def __enter__(self) -> LLMClient:
        return self

    def __exit__(self, _exc_type: object, _exc: object, _tb: object) -> None:
        self.close()

    @classmethod
    def from_env(cls, *, provider: LLMProvider | None = None) -> LLMClient:
        return cls.from_provider_config(provider=provider, provider_config=ProviderConfig())

    @classmethod
    def from_provider_config(
        cls,
        *,
        provider_config: ProviderConfig | None = None,
        provider: LLMProvider | None = None,
    ) -> LLMClient:
        provider_config = provider_config or ProviderConfig()
        cwd = os.getenv("OPENAI_CODEX_CWD", provider_config.cwd or "") or None
        model = os.getenv("OPENAI_CODEX_DEFAULT_MODEL", provider_config.model or "") or None
        reasoning_effort = (
            os.getenv("OPENAI_CODEX_REASONING_EFFORT", provider_config.reasoning_effort or "") or None
        )
        return cls(
            cwd=cwd,
            model=model,
            reasoning_effort=reasoning_effort,
            provider=provider or OpenAICodexProvider.from_env(provider_config=provider_config),
        )

    def close(self) -> None:
        if self._owns_provider and hasattr(self._provider, "close"):
            self._provider.close()

    def generate(
        self,
        prompt: str,
        *,
        instructions: str | None = None,
    ) -> LLMGenerationResult:
        request = LLMGenerateRequest(
            prompt=prompt,
            instructions=instructions if instructions is not None else self.instructions,
            model=self.model,
            reasoning_effort=self.reasoning_effort,
            tools=list(self.tools),
            skills=list(self.skills),
            output_schema=self.output_schema,
            summary=self.summary,
            cwd=self.cwd,
            extra_options=_merge_dicts(
                self.session_options,
                _merge_dicts(
                    self.run_options,
                    _drop_none(
                        model_provider=self.model_provider,
                        sandbox=self.sandbox,
                        sandbox_policy=self.sandbox_policy,
                        service_tier=self.service_tier,
                        config=self.session_config or None,
                    ),
                ),
            ) or {},
        )
        return self._provider.generate(request)

    def generate_structured(
        self,
        prompt: str,
        *,
        output_schema: Any,
        instructions: str | None = None,
    ) -> LLMGenerationResult:
        request = LLMGenerateRequest(
            prompt=prompt,
            instructions=instructions if instructions is not None else self.instructions,
            model=self.model,
            reasoning_effort=self.reasoning_effort,
            tools=list(self.tools),
            skills=list(self.skills),
            output_schema=output_schema,
            summary=self.summary,
            cwd=self.cwd,
            extra_options=_merge_dicts(
                self.session_options,
                _merge_dicts(
                    self.run_options,
                    _drop_none(
                        model_provider=self.model_provider,
                        sandbox=self.sandbox,
                        sandbox_policy=self.sandbox_policy,
                        service_tier=self.service_tier,
                        config=self.session_config or None,
                    ),
                ),
            ) or {},
        )
        return self._provider.generate(request)


def _drop_none(**kwargs: Any) -> dict[str, Any]:
    return {key: value for key, value in kwargs.items() if value is not None}


def _merge_dicts(
    base: dict[str, Any] | None,
    override: dict[str, Any] | None,
) -> dict[str, Any] | None:
    merged: dict[str, Any] = {}
    if base:
        merged.update(base)
    if override:
        merged.update(override)
    return merged or None
