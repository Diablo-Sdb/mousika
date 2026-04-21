from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class OpenAICodexToken:
    access: str
    account_id: str | None = None


class OpenAICodexAuthError(RuntimeError):
    pass


def get_openai_codex_token() -> OpenAICodexToken:
    try:
        from oauth_cli_kit import get_token
    except ImportError as exc:
        raise OpenAICodexAuthError(
            "oauth_cli_kit not installed. Run: pip install oauth-cli-kit"
        ) from exc

    try:
        token = get_token()
    except Exception as exc:
        raise OpenAICodexAuthError(f"Failed to read OpenAI Codex OAuth token: {exc}") from exc
    if token is None or not getattr(token, "access", None):
        raise OpenAICodexAuthError("No valid OpenAI Codex OAuth token found. Run login first.")
    return OpenAICodexToken(
        access=str(getattr(token, "access")),
        account_id=(str(getattr(token, "account_id")) if getattr(token, "account_id", None) is not None else None),
    )


def login_openai_codex(*, print_fn: Any | None = None, prompt_fn: Any | None = None) -> OpenAICodexToken:
    try:
        from oauth_cli_kit import get_token, login_oauth_interactive
    except ImportError as exc:
        raise OpenAICodexAuthError(
            "oauth_cli_kit not installed. Run: pip install oauth-cli-kit"
        ) from exc

    token = None
    try:
        token = get_token()
    except Exception:
        token = None
    if token is None or not getattr(token, "access", None):
        try:
            token = login_oauth_interactive(print_fn=print_fn, prompt_fn=prompt_fn)
        except Exception as exc:
            raise OpenAICodexAuthError(f"OpenAI Codex OAuth login failed: {exc}") from exc
    if token is None or not getattr(token, "access", None):
        raise OpenAICodexAuthError("OpenAI Codex OAuth login failed.")
    return OpenAICodexToken(
        access=str(getattr(token, "access")),
        account_id=(str(getattr(token, "account_id")) if getattr(token, "account_id", None) is not None else None),
    )
