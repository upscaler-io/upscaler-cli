"""Flags and commands that give the CLI the same capabilities as the MCP server."""

import json
from contextlib import contextmanager
from unittest.mock import AsyncMock, patch

import pytest
from click.testing import CliRunner

from upscaler_cli.cli.main import cli


@pytest.fixture
def runner():
    return CliRunner()


@contextmanager
def _mock_client(result):
    """Patch the client stack; yield the AsyncMock `request`."""
    with (
        patch("upscaler_cli.config.CLIConfig") as MC,
        patch("upscaler_cli.auth.token_store.TokenStore"),
        patch("upscaler_cli.client.UpscalerClient") as MockClient,
    ):
        MC.return_value.resolve_server_url.return_value = "https://api.example.com"
        MockClient.return_value.request = AsyncMock(return_value=result)
        yield MockClient.return_value.request


def _dry_run_data(runner, args):
    result = runner.invoke(cli, ["--json", *args, "--dry-run"])
    assert result.exit_code == 0, result.output
    return json.loads(result.output)["payload"]["data"]


class TestTodoParity:
    def test_create_private(self, runner):
        data = _dry_run_data(runner, ["todo", "create", "--title", "T", "--private"])
        assert data["isPrivate"] is True

    def test_create_asset_link(self, runner):
        data = _dry_run_data(
            runner,
            [
                "todo",
                "create",
                "--title",
                "T",
                "--asset-id",
                "d_1",
                "--asset-type",
                "document_definition",
            ],
        )
        assert data["assetId"] == "d_1"
        assert data["assetType"] == "document_definition"

    def test_create_asset_id_without_type_fails(self, runner):
        result = runner.invoke(
            cli, ["todo", "create", "--title", "T", "--asset-id", "d_1", "--dry-run"]
        )
        assert result.exit_code != 0
        assert "--asset-type" in result.output

    def test_update_public(self, runner):
        data = _dry_run_data(runner, ["todo", "update", "todo_1", "--public"])
        assert data == {"isPrivate": False}

    def test_update_private(self, runner):
        data = _dry_run_data(runner, ["todo", "update", "todo_1", "--private"])
        assert data == {"isPrivate": True}

    def test_close_reason(self, runner):
        with _mock_client({"success": True, "data": {"id": "todo_1"}}) as request:
            result = runner.invoke(cli, ["todo", "close", "todo_1", "--reason", "Done elsewhere"])
        assert result.exit_code == 0, result.output
        payload = request.call_args.kwargs["json"]
        assert payload["data"] == {"reasonOfClosed": "Done elsewhere"}


class TestListParity:
    def _filters(self, runner, args):
        with _mock_client({"success": True, "data": {"items": [], "total": 0}}) as request:
            result = runner.invoke(cli, args)
        assert result.exit_code == 0, result.output
        return json.loads(request.call_args.kwargs["params"]["filters"])

    def test_todos_status(self, runner):
        filters = self._filters(runner, ["list", "todos", "--status", "closed"])
        assert filters == {"status": "CLOSED"}

    def test_todos_type(self, runner):
        filters = self._filters(runner, ["list", "todos", "--type", "review"])
        assert filters == {"type": "review"}

    def test_definitions_type(self, runner):
        filters = self._filters(runner, ["list", "definitions", "--type", "register"])
        assert filters == {"type": "register"}

    def test_definitions_search(self, runner):
        filters = self._filters(runner, ["list", "definitions", "--search", "Risk"])
        assert filters == {"search": "Risk"}


class TestSearchParity:
    def _body(self, runner, args):
        with _mock_client({"success": True, "data": []}) as request:
            result = runner.invoke(cli, ["search", "q", *args])
        assert result.exit_code == 0, result.output
        return request.call_args.kwargs["json"]

    def test_published(self, runner):
        assert self._body(runner, ["--published"])["published"] is True

    def test_unpublished(self, runner):
        assert self._body(runner, ["--unpublished"])["published"] is False

    def test_published_omitted_by_default(self, runner):
        body = self._body(runner, [])
        assert "published" not in body
        assert "include_context" not in body

    def test_include_context(self, runner):
        assert self._body(runner, ["--include-context"])["include_context"] is True


_NODES = {
    "success": True,
    "data": [{"id": "rg_1", "title": "Risk Register", "description": "", "assetType": "register"}],
    "metadata": {"total_count": 1},
}


class TestSearchNodes:
    def test_request_params(self, runner):
        with _mock_client(_NODES) as request:
            result = runner.invoke(
                cli,
                [
                    "search-nodes",
                    "Risk",
                    "--asset-type",
                    "register",
                    "--asset-type",
                    "item",
                    "--tag-id",
                    "tag_1",
                ],
            )
        assert result.exit_code == 0, result.output
        args, kwargs = request.call_args
        assert args == ("GET", "/api/v1/nodes")
        assert kwargs["params"] == {
            "query": "Risk",
            "asset_types": "register,item",
            "tag_ids": "tag_1",
        }

    def test_human_output(self, runner):
        with _mock_client(_NODES):
            result = runner.invoke(cli, ["search-nodes", "Risk"])
        assert result.exit_code == 0, result.output
        assert "rg_1" in result.output
        assert "Risk Register" in result.output

    def test_failure_envelope_exits_non_zero(self, runner):
        failure = {"success": False, "error": {"message": "Invalid asset types"}, "data": []}
        with _mock_client(failure):
            result = runner.invoke(cli, ["search-nodes", "Risk", "--asset-type", "bogus"])
        assert result.exit_code != 0
        assert "Invalid asset types" in result.output


class TestManual:
    def test_section_request(self, runner):
        section = {
            "success": True,
            "data": {"section_id": "02-docs", "title": "Docs", "content": "# Docs\n\nBody"},
        }
        with _mock_client(section) as request:
            result = runner.invoke(cli, ["manual", "02-docs"])
        assert result.exit_code == 0, result.output
        args, kwargs = request.call_args
        assert args == ("GET", "/api/v1/manual")
        assert kwargs["params"] == {"section_id": "02-docs"}
        assert "# Docs" in result.output

    def test_index_human_output(self, runner):
        index = {
            "success": True,
            "data": {
                "sections": [{"section_id": "01-intro", "title": "Getting started", "bytes": 9}],
                "intro": "readme",
            },
        }
        with _mock_client(index) as request:
            result = runner.invoke(cli, ["manual"])
        assert result.exit_code == 0, result.output
        assert request.call_args.kwargs["params"] is None
        assert "01-intro" in result.output
        assert "Getting started" in result.output

    def test_failure_envelope_exits_non_zero(self, runner):
        failure = {"success": False, "error": {"message": "Unknown section_id 'x'."}, "data": {}}
        with _mock_client(failure):
            result = runner.invoke(cli, ["manual", "x"])
        assert result.exit_code != 0
        assert "Unknown section_id" in result.output
