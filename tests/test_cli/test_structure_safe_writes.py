"""Structure-safe body writes (platform A193): slate reads, patch-content,
--allow-lossy, valuesType inference and the CLI hints for the refusals."""

import json
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch

import pytest
from click.testing import CliRunner

from upscaler_cli.cli.main import cli

DOC = "d_abc123"


@pytest.fixture
def runner():
    return CliRunner()


@contextmanager
def mocked_api(result):
    with (
        patch("upscaler_cli.config.CLIConfig") as MC,
        patch("upscaler_cli.auth.token_store.TokenStore"),
        patch("upscaler_cli.client.UpscalerClient") as MockClient,
    ):
        MC.return_value.resolve_server_url.return_value = "https://api.example.com"
        request = AsyncMock(return_value=result)
        MockClient.return_value.request = request
        yield request


def dry_run_payload(runner, args):
    result = runner.invoke(cli, ["--json", *args, "--dry-run"])
    assert result.exit_code == 0, result.output
    return json.loads(result.output)["payload"]


class TestValuesTypeInference:
    """A Markdown string sent without valuesType was stored as a string, and
    the web designer could not open the document (A193 UAT on stg)."""

    @pytest.mark.parametrize(
        "args",
        [
            ["asset", "update-content", "--asset-id", DOC],
            ["asset", "create", "--type", "document_definition"],
            ["asset", "set-task-values", "--asset-id", "rd_1", "--task-id", "td_1"],
            ["asset", "set-lesson-values", "--asset-id", "cd_1", "--lesson-id", "cl_1"],
        ],
    )
    def test_string_values_default_to_markdown(self, runner, args):
        payload = dry_run_payload(runner, [*args, "--data", '{"values": "## 1 Scope"}'])
        assert payload["data"]["valuesType"] == "markdown"

    def test_slate_values_send_no_values_type(self, runner):
        payload = dry_run_payload(
            runner,
            ["asset", "update-content", "--asset-id", DOC, "--data", '{"values": []}'],
        )
        assert "valuesType" not in payload["data"]

    def test_string_values_as_slate_json_fail_locally(self, runner):
        result = runner.invoke(
            cli,
            [
                "asset",
                "update-content",
                "--asset-id",
                DOC,
                "--data",
                '{"values": "## 1 Scope"}',
                "--values-type",
                "slateJson",
            ],
        )
        assert result.exit_code == 1
        assert "--values-type markdown" in result.output


class TestAllowLossy:
    @pytest.mark.parametrize(
        "args",
        [
            ["asset", "update-content", "--asset-id", DOC],
            ["asset", "set-task-values", "--asset-id", "rd_1", "--task-id", "td_1"],
            ["asset", "set-lesson-values", "--asset-id", "cd_1", "--lesson-id", "cl_1"],
        ],
    )
    def test_flag_sends_allow_lossy(self, runner, args):
        payload = dry_run_payload(runner, [*args, "--data", '{"values": "# A"}', "--allow-lossy"])
        assert payload["data"]["allowLossy"] is True

    def test_without_flag_sends_nothing(self, runner):
        payload = dry_run_payload(
            runner, ["asset", "update-content", "--asset-id", DOC, "--data", '{"values": "# A"}']
        )
        assert "allowLossy" not in payload["data"]

    def test_lossy_refusal_names_blocks_and_the_flag(self, runner):
        refusal = {
            "success": False,
            "error": {
                "error_code": "LOSSY_WRITE",
                "message": "This body has blocks that a Markdown write changes or drops.",
                "details": {"lossyBlocks": [{"path": [5], "type": "h6"}]},
            },
        }
        with mocked_api(refusal):
            result = runner.invoke(
                cli,
                ["asset", "update-content", "--asset-id", DOC, "--data", '{"values": "# A"}'],
            )
        assert result.exit_code == 1
        assert "h6 at [5]" in result.output
        assert "--allow-lossy" in result.output
        assert "patch-content" in result.output


class TestPatchContent:
    BASE = ["asset", "patch-content", "--asset-id", DOC, "--expected-version", "v1"]

    def test_sends_patch_content_with_edits(self, runner):
        edits = [{"op": "replaceText", "find": "a", "replace": "b"}]
        payload = dry_run_payload(runner, [*self.BASE, "--data", json.dumps(edits)])
        assert payload == {
            "operation": "patch_content",
            "asset_id": DOC,
            "data": {"expectedVersion": "v1", "edits": edits},
        }

    def test_accepts_an_edits_object_and_a_task_id(self, runner):
        payload = dry_run_payload(
            runner,
            [
                "asset",
                "patch-content",
                "--asset-id",
                "rd_1",
                "--task-id",
                "td_1",
                "--expected-version",
                "v1",
                "--data",
                '{"edits": [{"op": "remove", "path": [0]}]}',
            ],
        )
        assert payload["data"]["taskDefinitionId"] == "td_1"
        assert payload["data"]["edits"] == [{"op": "remove", "path": [0]}]

    @pytest.mark.parametrize(
        "args, message",
        [
            (["--asset-id", "rd_1"], "--task-id"),
            (["--asset-id", "cd_1"], "--lesson-id"),
            (["--asset-id", DOC, "--task-id", "td_1", "--lesson-id", "cl_1"], "not both"),
        ],
    )
    def test_body_selector_usage_errors(self, runner, args, message):
        result = runner.invoke(
            cli,
            [
                "asset",
                "patch-content",
                *args,
                "--expected-version",
                "v1",
                "--data",
                '[{"op": "remove", "path": [0]}]',
            ],
        )
        assert result.exit_code == 2
        assert message in result.output

    def test_empty_edits_fail_locally(self, runner):
        result = runner.invoke(cli, [*self.BASE, "--data", "[]"])
        assert result.exit_code == 2
        assert "non-empty" in result.output

    def test_prints_new_body_version(self, runner):
        ok = {
            "success": True,
            "data": {"assetId": DOC, "version": "v2", "changed": True, "changedPaths": [[1]]},
        }
        with mocked_api(ok):
            result = runner.invoke(cli, [*self.BASE, "--data", '[{"op": "remove", "path": [1]}]'])
        assert result.exit_code == 0
        assert "bodyVersion: v2" in result.output
        assert "changed" in result.output

    def test_version_conflict_says_how_to_reread(self, runner):
        refusal = {
            "success": False,
            "error": {"error_code": "VERSION_CONFLICT", "message": "The body changed."},
        }
        with mocked_api(refusal):
            result = runner.invoke(cli, [*self.BASE, "--data", '[{"op": "remove", "path": [1]}]'])
        assert result.exit_code == 1
        assert "--format slate --lane designer" in result.output
        assert "--expected-version" in result.output


class TestSlateRead:
    def test_slate_format_is_accepted_and_printed(self, runner):
        slate = {"values": [{"type": "paragraph"}], "bodyVersion": "v1", "fidelity": {}}
        with mocked_api({"success": True, "data": {"slate": slate}}) as request:
            result = runner.invoke(cli, ["get", DOC, "--format", "slate", "--lane", "designer"])
        assert result.exit_code == 0, result.output
        assert request.call_args.kwargs["params"]["format"] == "slate"
        assert '"bodyVersion": "v1"' in result.output

    def test_lossy_markdown_read_warns_on_stderr(self, runner):
        data = {
            "markdown": "# A",
            "fidelity": {"lossless": False, "lossyBlocks": [{"path": [5], "type": "h6"}]},
        }
        with mocked_api({"success": True, "data": data}):
            result = runner.invoke(cli, ["get", DOC, "--format", "markdown"])
        assert result.exit_code == 0
        assert "h6 at [5]" in result.output
        assert "patch-content" in result.output
