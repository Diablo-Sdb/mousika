from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import tomllib


DEFAULT_CONFIG_FILENAME = "mousika.toml"
SUPPORTED_PROVIDER_NAMES = {"openai_codex"}


@dataclass(slots=True)
class ProviderConfig:
    name: str | None = None
    model: str | None = None
    base_url: str | None = None
    timeout_seconds: float | None = None
    cwd: str | None = None
    reasoning_effort: str | None = None


@dataclass(slots=True)
class CLIConfig:
    provider: ProviderConfig


def load_cli_config(config_path: str | None = None) -> CLIConfig:
    resolved_path = resolve_config_path(config_path)
    if resolved_path is None:
        return CLIConfig(provider=ProviderConfig())

    try:
        raw_config = tomllib.loads(resolved_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if config_path or os.getenv("MOUSIKA_CONFIG"):
            raise ValueError(f"CLI config file not found: {resolved_path}")
        return CLIConfig(provider=ProviderConfig())
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"Invalid CLI config file at {resolved_path}: {exc}") from exc

    provider_raw = raw_config.get("provider")
    if provider_raw is None:
        provider_raw = {}
    if not isinstance(provider_raw, dict):
        raise ValueError(f"Invalid CLI config file at {resolved_path}: [provider] must be a table.")

    return CLIConfig(provider=_parse_provider_config(provider_raw, source_path=resolved_path))


def resolve_config_path(config_path: str | None = None) -> Path | None:
    candidate = config_path or os.getenv("MOUSIKA_CONFIG")
    if candidate:
        return Path(candidate).expanduser()

    current_dir_candidate = Path.cwd() / DEFAULT_CONFIG_FILENAME
    if current_dir_candidate.exists():
        return current_dir_candidate
    return None


def _parse_provider_config(raw_config: dict[str, Any], *, source_path: Path) -> ProviderConfig:
    timeout_raw = raw_config.get("timeout_seconds")
    timeout_seconds: float | None
    if timeout_raw is None:
        timeout_seconds = None
    else:
        try:
            timeout_seconds = float(timeout_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Invalid CLI config file at {source_path}: provider.timeout_seconds must be a number."
            ) from exc

    provider_name = _coerce_optional_string(raw_config.get("name"))
    if provider_name is not None and provider_name not in SUPPORTED_PROVIDER_NAMES:
        supported_names = ", ".join(sorted(SUPPORTED_PROVIDER_NAMES))
        raise ValueError(
            f"Invalid CLI config file at {source_path}: provider.name must be one of: {supported_names}."
        )

    return ProviderConfig(
        name=provider_name,
        model=_coerce_optional_string(raw_config.get("model")),
        base_url=_coerce_optional_string(raw_config.get("base_url")),
        timeout_seconds=timeout_seconds,
        cwd=_coerce_optional_string(raw_config.get("cwd")),
        reasoning_effort=_coerce_optional_string(raw_config.get("reasoning_effort")),
    )


def _coerce_optional_string(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return str(value)
