from __future__ import annotations

import argparse
import multiprocessing
import sys
from collections.abc import Sequence
from queue import Empty


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mousika",
        description="Utilities for Mousika document compilation and LLM testing.",
    )
    subparsers = parser.add_subparsers(dest="command")

    generate_parser = subparsers.add_parser(
        "generate",
        help="Run a simple LLM generation using the current Codex environment.",
    )
    generate_parser.add_argument("prompt", help="Prompt to send to the LLM.")
    generate_parser.add_argument(
        "--instructions",
        "--system-prompt",
        dest="instructions",
        help="Optional high-priority instructions.",
    )
    generate_parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Maximum seconds to wait. Use 0 to disable the timeout.",
    )

    subparsers.add_parser(
        "login",
        help="Authenticate the current OpenAI Codex environment.",
    )

    return parser


def _generate_worker(
    prompt: str,
    instructions: str | None,
    result_queue: multiprocessing.Queue[tuple[str, str]],
) -> None:
    from mousika.llm import LLMClient

    try:
        client = LLMClient(instructions=instructions)
        result = client.generate(prompt)
    except Exception as exc:
        result_queue.put(("error", str(exc)))
        return

    result_queue.put(("ok", result.text or ""))


def _run_generate_in_subprocess(
    prompt: str,
    *,
    instructions: str | None,
    timeout: float,
) -> tuple[str, str]:
    result_queue: multiprocessing.Queue[tuple[str, str]] = multiprocessing.Queue()
    process = multiprocessing.Process(
        target=_generate_worker,
        args=(prompt, instructions, result_queue),
    )
    process.start()
    process.join(None if timeout <= 0 else timeout)

    if process.is_alive():
        process.terminate()
        process.join()
        return (
            "timeout",
            f"Generation timed out after {timeout:g}s. Pass --timeout 0 to disable the timeout.",
        )

    try:
        return result_queue.get_nowait()
    except Empty:
        return ("error", "Generation failed without returning a result.")


def run_generate(
    prompt: str,
    *,
    instructions: str | None = None,
    timeout: float = 60.0,
) -> int:
    status, payload = _run_generate_in_subprocess(
        prompt,
        instructions=instructions,
        timeout=timeout,
    )

    if status == "error":
        print(f"Generation failed: {payload}", file=sys.stderr)
        return 1
    if status == "timeout":
        print(payload, file=sys.stderr)
        return 124

    if payload:
        print(payload)
    return 0


def run_login() -> int:
    try:
        from mousika.llm import OpenAICodexProvider

        provider = OpenAICodexProvider.from_env()
        token = provider.login(print_fn=print, prompt_fn=input)
    except ImportError:
        print("oauth_cli_kit not installed. Run: pip install oauth-cli-kit", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Login failed: {exc}", file=sys.stderr)
        return 1

    account_id = getattr(token, "account_id", None)
    if account_id:
        print(f"Authenticated with OpenAI Codex ({account_id})")
    else:
        print("Authenticated with OpenAI Codex")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "login":
        return run_login()
    if args.command == "generate":
        return run_generate(
            args.prompt,
            instructions=args.instructions,
            timeout=args.timeout,
        )

    parser.print_help()
    return 0
