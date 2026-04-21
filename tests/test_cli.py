from __future__ import annotations

import io
import unittest
from types import SimpleNamespace
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from mousika import cli


class CLIIntegrationTestCase(unittest.TestCase):
    def test_main_runs_login_command(self) -> None:
        stdout = io.StringIO()
        with patch("mousika.cli.run_login", return_value=0) as run_login:
            with redirect_stdout(stdout):
                exit_code = cli.main(["login"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), "")
        run_login.assert_called_once_with()

    def test_main_runs_generate_command(self) -> None:
        stdout = io.StringIO()
        with patch("mousika.cli.run_generate", return_value=0) as run_generate:
            with redirect_stdout(stdout):
                exit_code = cli.main(
                    ["generate", "hello", "--system-prompt", "be terse", "--timeout", "5"]
                )

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout.getvalue(), "")
        run_generate.assert_called_once_with(
            "hello",
            system_prompt="be terse",
            timeout=5.0,
        )

    def test_run_generate_prints_result(self) -> None:
        stdout = io.StringIO()

        with patch("mousika.cli._run_generate_in_subprocess", return_value=("ok", "hello")):
            with redirect_stdout(stdout):
                exit_code = cli.run_generate("hello", system_prompt="be terse", timeout=5.0)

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


if __name__ == "__main__":
    unittest.main()
