from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
from datetime import datetime
from typing import Callable
from dataclasses import asdict, is_dataclass
from collections.abc import Sequence
from pathlib import Path
from queue import Empty

from mousika.config import load_cli_config

DEFAULT_GENERATE_INSTRUCTIONS = (
    "You are a helpful assistant. Answer the user's prompt directly and concisely."
)
DEFAULT_OUTLINE_DOMAIN_REFERENCE_PATHS = (
    ("巨杉产品核心概念词典", Path(__file__).resolve().parents[2] / "docs" / "samples" / "巨杉产品核心概念词典.md"),
    ("巨杉生产系统概念介绍", Path(__file__).resolve().parents[2] / "docs" / "samples" / "巨杉生产系统概念介绍.md"),
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mousika",
        description="Utilities for Mousika document compilation and LLM testing.",
    )
    parser.add_argument(
        "--config",
        help="Optional path to a mousika TOML config file. Defaults to ./mousika.toml or MOUSIKA_CONFIG.",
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

    compilation_parser = subparsers.add_parser(
        "compilation",
        help="Run document compilation stages against a Markdown document.",
    )
    compilation_subparsers = compilation_parser.add_subparsers(dest="compilation_command")

    build_doc_tree_parser = compilation_subparsers.add_parser(
        "build-doc-tree",
        help="Build a DocTree from a Markdown file.",
    )
    _add_compilation_document_arguments(build_doc_tree_parser)

    extract_outline_parser = compilation_subparsers.add_parser(
        "extract-outline",
        help="Extract a DocumentOutline from a Markdown file.",
    )
    _add_compilation_document_arguments(extract_outline_parser)

    return parser


def _add_compilation_document_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("markdown_path", help="Path to the Markdown document.")
    parser.add_argument("--doc-id", help="Optional explicit document ID.")
    parser.add_argument("--doc-name", help="Optional explicit document name.")


def _read_markdown_document(
    markdown_path: str,
    *,
    doc_id: str | None = None,
    doc_name: str | None = None,
) -> tuple[str, str, str]:
    path = Path(markdown_path)
    markdown = path.read_text(encoding="utf-8")
    resolved_doc_id = doc_id or path.as_posix()
    resolved_doc_name = doc_name or path.name
    return resolved_doc_id, resolved_doc_name, markdown


def _to_jsonable(value: object) -> object:
    if is_dataclass(value):
        return {key: _to_jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {str(key): _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_jsonable(item) for item in value]
    return value


def _print_json(value: object) -> None:
    print(json.dumps(_to_jsonable(value), ensure_ascii=False, indent=2))


def _outline_debug_enabled() -> bool:
    raw = os.environ.get("MOUSIKA_DEBUG_OUTLINE", "")
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _make_outline_debug_logger() -> Callable[[str], None]:
    def _debug(message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[mousika:outline:{timestamp}] {message}", file=sys.stderr)

    return _debug


def _load_outline_domain_knowledge():
    from mousika.document_compilation import DomainKnowledge

    knowledge = []
    for title, path in DEFAULT_OUTLINE_DOMAIN_REFERENCE_PATHS:
        try:
            content = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if content:
            knowledge.append(DomainKnowledge(title=title, content=content))
    return tuple(knowledge)


def _generate_worker(
    prompt: str,
    instructions: str | None,
    config_path: str | None,
    result_queue: multiprocessing.Queue[tuple[str, str]],
) -> None:
    from mousika.llm import LLMClient
    from mousika.config import load_cli_config

    try:
        config = load_cli_config(config_path)
        client = LLMClient.from_provider_config(provider_config=config.provider)
        result = client.generate(prompt, instructions=_resolve_generate_instructions(instructions))
    except ValueError as exc:
        result_queue.put(("error", str(exc)))
        return
    except Exception as exc:
        result_queue.put(("error", str(exc)))
        return

    if result.finish_reason == "error":
        result_queue.put(("error", result.error_message or "Generation failed."))
        return

    if result.text:
        result_queue.put(("ok", result.text))
        return

    details: list[str] = ["Generation returned no text output."]
    if result.finish_reason:
        details.append(f"finish_reason={result.finish_reason}")
    if result.error_message:
        details.append(result.error_message)
    if result.unsupported_request_fields:
        details.append(
            "unsupported_request_fields=" + ",".join(result.unsupported_request_fields)
        )
    result_queue.put(("empty", " ".join(details)))


def _resolve_generate_instructions(instructions: str | None) -> str:
    return instructions or DEFAULT_GENERATE_INSTRUCTIONS


def _run_generate_in_subprocess(
    prompt: str,
    *,
    instructions: str | None,
    config_path: str | None,
    timeout: float,
) -> tuple[str, str]:
    result_queue: multiprocessing.Queue[tuple[str, str]] = multiprocessing.Queue()
    process = multiprocessing.Process(
        target=_generate_worker,
        args=(prompt, instructions, config_path, result_queue),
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
    config_path: str | None = None,
    timeout: float = 60.0,
) -> int:
    status, payload = _run_generate_in_subprocess(
        prompt,
        instructions=instructions,
        config_path=config_path,
        timeout=timeout,
    )

    if status == "error":
        print(f"Generation failed: {payload}", file=sys.stderr)
        return 1
    if status == "empty":
        print(payload, file=sys.stderr)
        return 1
    if status == "timeout":
        print(payload, file=sys.stderr)
        return 124

    if payload:
        print(payload)
    return 0


def run_login(*, config_path: str | None = None) -> int:
    try:
        from mousika.llm import OpenAICodexProvider

        config = load_cli_config(config_path)
        provider = OpenAICodexProvider.from_env(provider_config=config.provider)
        token = provider.login(print_fn=print, prompt_fn=input)
    except ValueError as exc:
        print(f"Login failed: {exc}", file=sys.stderr)
        return 1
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


def run_build_doc_tree(
    markdown_path: str,
    *,
    doc_id: str | None = None,
    doc_name: str | None = None,
) -> int:
    try:
        from mousika.document_compilation import build_doc_tree

        resolved_doc_id, resolved_doc_name, markdown = _read_markdown_document(
            markdown_path,
            doc_id=doc_id,
            doc_name=doc_name,
        )
        doc_tree = build_doc_tree(
            doc_id=resolved_doc_id,
            doc_name=resolved_doc_name,
            doc_path=markdown_path,
            markdown=markdown,
        )
    except Exception as exc:
        print(f"Build DocTree failed: {exc}", file=sys.stderr)
        return 1

    _print_json(doc_tree)
    return 0


def run_extract_outline(
    markdown_path: str,
    *,
    doc_id: str | None = None,
    doc_name: str | None = None,
    config_path: str | None = None,
) -> int:
    try:
        from mousika.document_compilation import (
            LLMOutlineNormalizer,
            build_doc_tree,
            build_document_outline,
            build_outline_extraction_prompt_builder,
        )
        from mousika.llm import LLMClient

        debug_logger = _make_outline_debug_logger() if _outline_debug_enabled() else None
        if debug_logger is not None:
            debug_logger(f"extract_outline_start path={markdown_path!r}")
        resolved_doc_id, resolved_doc_name, markdown = _read_markdown_document(
            markdown_path,
            doc_id=doc_id,
            doc_name=doc_name,
        )
        if debug_logger is not None:
            debug_logger(
                f"markdown_loaded doc_id={resolved_doc_id!r} doc_name={resolved_doc_name!r} chars={len(markdown)}"
            )
        doc_tree = build_doc_tree(
            doc_id=resolved_doc_id,
            doc_name=resolved_doc_name,
            doc_path=markdown_path,
            markdown=markdown,
        )
        if debug_logger is not None:
            debug_logger("doc_tree_built")
        config = load_cli_config(config_path)
        if debug_logger is not None:
            provider_name = type(config.provider).__name__
            debug_logger(f"config_loaded provider={provider_name}")
        client = LLMClient.from_provider_config(provider_config=config.provider)
        if debug_logger is not None:
            debug_logger("llm_client_created")
        prompt_builder = build_outline_extraction_prompt_builder(
            domain_knowledge=_load_outline_domain_knowledge(),
        )
        normalizer = LLMOutlineNormalizer(client=client, prompt_builder=prompt_builder, debug_logger=debug_logger)
        try:
            outline = build_document_outline(doc_tree, normalizer=normalizer, debug_logger=debug_logger)
        finally:
            client.close()
            if debug_logger is not None:
                debug_logger("llm_client_closed")
    except Exception as exc:
        print(f"Extract outline failed: {exc}", file=sys.stderr)
        return 1

    _print_json(outline)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "login":
        return run_login(config_path=args.config)
    if args.command == "generate":
        return run_generate(
            args.prompt,
            instructions=args.instructions,
            config_path=args.config,
            timeout=args.timeout,
        )
    if args.command == "compilation":
        if args.compilation_command == "build-doc-tree":
            return run_build_doc_tree(
                args.markdown_path,
                doc_id=args.doc_id,
                doc_name=args.doc_name,
            )
        if args.compilation_command == "extract-outline":
            return run_extract_outline(
                args.markdown_path,
                doc_id=args.doc_id,
                doc_name=args.doc_name,
                config_path=args.config,
            )
        compilation_parser = parser._subparsers._group_actions[0].choices["compilation"]
        compilation_parser.print_help()
        return 0

    parser.print_help()
    return 0
