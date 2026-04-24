from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from mousika import cli
from mousika.config import load_cli_config


class CLIIntegrationTestCase(unittest.TestCase):
    def test_resolve_generate_instructions_uses_default(self) -> None:
        self.assertEqual(
            cli._resolve_generate_instructions(None),
            cli.DEFAULT_GENERATE_INSTRUCTIONS,
        )

    def test_resolve_generate_instructions_prefers_explicit_value(self) -> None:
        self.assertEqual(
            cli._resolve_generate_instructions("be terse"),
            "be terse",
        )

    def test_main_runs_login_command(self) -> None:
        stdout = io.StringIO()
        with patch("mousika.cli.run_login", return_value=0) as run_login:
            with redirect_stdout(stdout):
                exit_code = cli.main(["login"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), "")
        run_login.assert_called_once_with(config_path=None)

    def test_main_runs_login_command_with_config(self) -> None:
        stdout = io.StringIO()
        with patch("mousika.cli.run_login", return_value=0) as run_login:
            with redirect_stdout(stdout):
                exit_code = cli.main(["--config", "custom.toml", "login"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), "")
        run_login.assert_called_once_with(config_path="custom.toml")

    def test_main_runs_generate_command(self) -> None:
        stdout = io.StringIO()
        with patch("mousika.cli.run_generate", return_value=0) as run_generate:
            with redirect_stdout(stdout):
                exit_code = cli.main(
                    ["generate", "hello", "--instructions", "be terse", "--timeout", "5"]
                )

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), "")
        run_generate.assert_called_once_with(
            "hello",
            instructions="be terse",
            config_path=None,
            timeout=5.0,
        )

    def test_main_runs_generate_command_with_config(self) -> None:
        stdout = io.StringIO()
        with patch("mousika.cli.run_generate", return_value=0) as run_generate:
            with redirect_stdout(stdout):
                exit_code = cli.main(
                    ["--config", "custom.toml", "generate", "hello", "--timeout", "5"]
                )

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), "")
        run_generate.assert_called_once_with(
            "hello",
            instructions=None,
            config_path="custom.toml",
            timeout=5.0,
        )

    def test_main_runs_compilation_build_doc_tree_command(self) -> None:
        stdout = io.StringIO()
        with patch("mousika.cli.run_build_doc_tree", return_value=0) as run_build_doc_tree:
            with redirect_stdout(stdout):
                exit_code = cli.main(
                    [
                        "compilation",
                        "build-doc-tree",
                        "docs/deploy-plan.md",
                        "--doc-id",
                        "doc-1",
                        "--doc-name",
                        "deploy-plan.md",
                    ]
                )

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), "")
        run_build_doc_tree.assert_called_once_with(
            "docs/deploy-plan.md",
            doc_id="doc-1",
            doc_name="deploy-plan.md",
        )

    def test_main_runs_compilation_extract_outline_command(self) -> None:
        stdout = io.StringIO()
        with patch("mousika.cli.run_extract_outline", return_value=0) as run_extract_outline:
            with redirect_stdout(stdout):
                exit_code = cli.main(
                    [
                        "compilation",
                        "extract-outline",
                        "docs/deploy-plan.md",
                    ]
                )

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), "")
        run_extract_outline.assert_called_once_with(
            "docs/deploy-plan.md",
            doc_id=None,
            doc_name=None,
            config_path=None,
        )

    def test_run_generate_prints_result(self) -> None:
        stdout = io.StringIO()

        with patch("mousika.cli._run_generate_in_subprocess", return_value=("ok", "hello")):
            with redirect_stdout(stdout):
                exit_code = cli.run_generate("hello", instructions="be terse", timeout=5.0)

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue().strip(), "hello")

    def test_run_generate_prints_error_for_generation_failure(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()

        with patch("mousika.cli._run_generate_in_subprocess", return_value=("error", "boom")):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                exit_code = cli.run_generate("hello", timeout=5.0)

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("Generation failed: boom", stderr.getvalue())

    def test_run_generate_times_out(self) -> None:
        stderr = io.StringIO()

        with patch(
            "mousika.cli._run_generate_in_subprocess",
            return_value=("timeout", "Generation timed out after 5s. Pass --timeout 0 to disable the timeout."),
        ):
            with redirect_stderr(stderr):
                exit_code = cli.run_generate("hello", timeout=5.0)

        self.assertEqual(exit_code, 124)
        self.assertIn("Generation timed out after 5s", stderr.getvalue())

    def test_run_generate_prints_error_when_provider_returns_empty_text(self) -> None:
        stderr = io.StringIO()

        with patch(
            "mousika.cli._run_generate_in_subprocess",
            return_value=("empty", "Generation returned no text output. finish_reason=stop"),
        ):
            with redirect_stderr(stderr):
                exit_code = cli.run_generate("hello", timeout=5.0)

        self.assertEqual(exit_code, 1)
        self.assertIn("Generation returned no text output.", stderr.getvalue())

    def test_run_build_doc_tree_prints_json(self) -> None:
        stdout = io.StringIO()

        with tempfile.TemporaryDirectory() as tmp_dir:
            markdown_path = Path(tmp_dir) / "deploy-plan.md"
            markdown_path.write_text("## Stage\nStep\n", encoding="utf-8")

            with redirect_stdout(stdout):
                exit_code = cli.run_build_doc_tree(
                    str(markdown_path),
                    doc_id="doc-1",
                )

        self.assertEqual(exit_code, 0)
        output = stdout.getvalue()
        self.assertIn('"doc_id": "doc-1"', output)
        self.assertIn('"doc_name": "deploy-plan.md"', output)
        self.assertIn('"summary": null', output)
        self.assertIn('"node_type": "document"', output)

    def test_run_extract_outline_prints_json(self) -> None:
        stdout = io.StringIO()

        with tempfile.TemporaryDirectory() as tmp_dir:
            markdown_path = Path(tmp_dir) / "deploy-plan.md"
            markdown_path.write_text("## Stage\nStep\n", encoding="utf-8")

            fake_client = SimpleNamespace(close=lambda: None)
            fake_outline = {
                "doc_id": "doc-1",
                "section_overview": [
                    {
                        "section_id": "SEC-001",
                        "title": "Overview",
                    }
                ],
                "sections": [
                    {
                        "section_id": "SEC-001",
                        "title": "Overview",
                        "purpose": "Summarize the plan.",
                        "items": [],
                        "requirements": [],
                        "deliverables": [],
                    }
                ],
            }
            with patch("mousika.cli.load_cli_config", return_value=SimpleNamespace(provider=SimpleNamespace())):
                with patch("mousika.llm.LLMClient.from_provider_config", return_value=fake_client):
                    with patch("mousika.document_compilation.build_document_outline", return_value=fake_outline):
                        with redirect_stdout(stdout):
                            exit_code = cli.run_extract_outline(
                                str(markdown_path),
                                doc_id="doc-1",
                            )

        self.assertEqual(exit_code, 0)
        output = stdout.getvalue()
        self.assertIn('"doc_id": "doc-1"', output)
        self.assertIn('"section_id": "SEC-001"', output)
        self.assertIn('"title": "Overview"', output)

    def test_run_extract_outline_prints_debug_logs_when_enabled(self) -> None:
        stdout = io.StringIO()
        stderr = io.StringIO()

        with tempfile.TemporaryDirectory() as tmp_dir:
            markdown_path = Path(tmp_dir) / "deploy-plan.md"
            markdown_path.write_text("## Stage\nStep\n", encoding="utf-8")

            fake_client = SimpleNamespace(close=lambda: None)
            fake_outline = {
                "doc_id": "doc-1",
                "section_overview": [
                    {
                        "section_id": "SEC-001",
                        "title": "Overview",
                    }
                ],
                "sections": [
                    {
                        "section_id": "SEC-001",
                        "title": "Overview",
                        "purpose": "Summarize the plan.",
                        "items": [],
                        "requirements": [],
                        "deliverables": [],
                    }
                ],
            }
            with patch.dict("os.environ", {"MOUSIKA_DEBUG_OUTLINE": "1"}, clear=False):
                with patch("mousika.cli.load_cli_config", return_value=SimpleNamespace(provider=SimpleNamespace())):
                    with patch("mousika.llm.LLMClient.from_provider_config", return_value=fake_client):
                        with patch("mousika.document_compilation.build_document_outline", return_value=fake_outline):
                            with redirect_stdout(stdout), redirect_stderr(stderr):
                                exit_code = cli.run_extract_outline(
                                    str(markdown_path),
                                    doc_id="doc-1",
                                )

        self.assertEqual(exit_code, 0)
        self.assertIn('"doc_id": "doc-1"', stdout.getvalue())
        self.assertIn("[mousika:outline:", stderr.getvalue())
        self.assertIn("extract_outline_start", stderr.getvalue())
        self.assertIn("llm_client_created", stderr.getvalue())
        self.assertIn("llm_client_closed", stderr.getvalue())

    def test_run_extract_outline_prints_error_when_llm_is_unavailable(self) -> None:
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp_dir:
            markdown_path = Path(tmp_dir) / "deploy-plan.md"
            markdown_path.write_text("## Stage\nStep\n", encoding="utf-8")

            with redirect_stderr(stderr):
                with patch("mousika.cli.load_cli_config", return_value=SimpleNamespace(provider=SimpleNamespace())):
                    with patch("mousika.llm.LLMClient.from_provider_config", side_effect=RuntimeError("no llm")):
                        exit_code = cli.run_extract_outline(
                            str(markdown_path),
                            doc_id="doc-1",
                        )

        self.assertEqual(exit_code, 1)
        self.assertIn("Extract outline failed: no llm", stderr.getvalue())

    def test_load_outline_domain_knowledge_reads_selected_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            reference_path = Path(tmp_dir) / "domain.md"
            reference_path.write_text("Domain concept text.", encoding="utf-8")

            with patch.object(
                cli,
                "DEFAULT_OUTLINE_DOMAIN_REFERENCE_PATHS",
                (("Domain Concepts", reference_path), ("Missing", Path(tmp_dir) / "missing.md")),
            ):
                knowledge = cli._load_outline_domain_knowledge()

        self.assertEqual(len(knowledge), 1)
        self.assertEqual(knowledge[0].title, "Domain Concepts")
        self.assertEqual(knowledge[0].content, "Domain concept text.")

    def test_default_outline_domain_references_include_sequoiadb_files(self) -> None:
        self.assertEqual(
            [title for title, _path in cli.DEFAULT_OUTLINE_DOMAIN_REFERENCE_PATHS],
            ["巨杉产品核心概念词典", "巨杉生产系统概念介绍"],
        )
        self.assertEqual(
            [path.name for _title, path in cli.DEFAULT_OUTLINE_DOMAIN_REFERENCE_PATHS],
            ["巨杉产品核心概念词典.md", "巨杉生产系统概念介绍.md"],
        )

    def test_run_build_doc_tree_prints_error_when_markdown_file_is_missing(self) -> None:
        stderr = io.StringIO()

        with redirect_stderr(stderr):
            exit_code = cli.run_build_doc_tree("D:/src/mousika/does-not-exist.md")

        self.assertEqual(exit_code, 1)
        self.assertIn("Build DocTree failed:", stderr.getvalue())

    def test_run_login_prints_success(self) -> None:
        stdout = io.StringIO()

        fake_provider = SimpleNamespace(
            login=lambda print_fn, prompt_fn: SimpleNamespace(access="token-123", account_id="acct-1")
        )

        with patch("mousika.llm.OpenAICodexProvider.from_env", return_value=fake_provider):
            with redirect_stdout(stdout):
                exit_code = cli.run_login()

        self.assertEqual(exit_code, 0)
        self.assertIn("Authenticated with OpenAI Codex (acct-1)", stdout.getvalue())

    def test_run_login_prints_error_when_provider_login_fails(self) -> None:
        stderr = io.StringIO()

        fake_provider = SimpleNamespace(
            login=lambda print_fn, prompt_fn: (_ for _ in ()).throw(RuntimeError("boom"))
        )

        with patch("mousika.llm.OpenAICodexProvider.from_env", return_value=fake_provider):
            with redirect_stderr(stderr):
                exit_code = cli.run_login()

        self.assertEqual(exit_code, 1)
        self.assertIn("Login failed: boom", stderr.getvalue())

    def test_run_login_prints_error_when_dependency_missing(self) -> None:
        stderr = io.StringIO()

        with patch("mousika.llm.OpenAICodexProvider.from_env", side_effect=ImportError()):
            with redirect_stderr(stderr):
                exit_code = cli.run_login()

        self.assertEqual(exit_code, 1)
        self.assertIn("oauth_cli_kit not installed", stderr.getvalue())

    def test_main_prints_help_without_subcommand(self) -> None:
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            exit_code = cli.main([])

        self.assertEqual(exit_code, 0)
        self.assertIn("generate", stdout.getvalue())

    def test_main_prints_compilation_help_without_stage_subcommand(self) -> None:
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            exit_code = cli.main(["compilation"])

        self.assertEqual(exit_code, 0)
        self.assertIn("build-doc-tree", stdout.getvalue())
        self.assertIn("extract-outline", stdout.getvalue())


class CLIConfigTestCase(unittest.TestCase):
    def test_load_cli_config_reads_provider_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_path = Path(tmp_dir) / "mousika.toml"
            config_path.write_text(
                "\n".join(
                    [
                        "[provider]",
                        'name = "openai_codex"',
                        'model = "gpt-5"',
                        'base_url = "https://example.invalid/responses"',
                        "timeout_seconds = 12.5",
                        'cwd = "D:\\\\src\\\\mousika"',
                        'reasoning_effort = "low"',
                    ]
                ),
                encoding="utf-8",
            )

            config = load_cli_config(str(config_path))

        self.assertEqual(config.provider.name, "openai_codex")
        self.assertEqual(config.provider.model, "gpt-5")
        self.assertEqual(config.provider.base_url, "https://example.invalid/responses")
        self.assertEqual(config.provider.timeout_seconds, 12.5)
        self.assertEqual(config.provider.cwd, "D:\\src\\mousika")
        self.assertEqual(config.provider.reasoning_effort, "low")

    def test_load_cli_config_returns_empty_provider_when_file_missing(self) -> None:
        with self.assertRaisesRegex(ValueError, "CLI config file not found"):
            load_cli_config("D:\\src\\mousika\\does-not-exist.toml")

    def test_load_cli_config_rejects_unknown_provider_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            config_path = Path(tmp_dir) / "mousika.toml"
            config_path.write_text(
                "\n".join(
                    [
                        "[provider]",
                        'name = "anthropic"',
                    ]
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "provider.name must be one of"):
                load_cli_config(str(config_path))


if __name__ == "__main__":
    unittest.main()
