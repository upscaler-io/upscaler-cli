"""search-nodes command: find assets by name or keyword."""

import asyncio

import click

from upscaler_cli.cli.context import pass_context
from upscaler_cli.cli.helpers import handle_error, raise_on_envelope_error


@click.command("search-nodes")
@click.argument("query")
@click.option(
    "--asset-type",
    "asset_types",
    multiple=True,
    help=(
        "Only assets of this type; repeat for several (e.g. register, item, "
        "document, record, todo, member). The server lists the valid types."
    ),
)
@click.option("--tag-id", "tag_ids", multiple=True, help="Only assets with this tag id; repeat.")
@pass_context
def search_nodes(ctx, query, asset_types, tag_ids):
    """Find assets by name or keyword, across the organization.

    Unlike `search`, this matches titles, not document content.

    Examples:
        upscaler search-nodes "Risk"
        upscaler search-nodes "Supplier" --asset-type register --asset-type item
        upscaler --json search-nodes "Policy" --tag-id tag_123
    """
    from upscaler_cli.cli.helpers import make_client
    from upscaler_cli.formatters.json_fmt import format_json
    from upscaler_cli.formatters.table import format_table

    if not query.strip():
        raise click.BadParameter("QUERY cannot be empty.", param_hint="QUERY")

    params = {"query": query}
    if asset_types:
        params["asset_types"] = ",".join(asset_types)
    if tag_ids:
        params["tag_ids"] = ",".join(tag_ids)

    client = make_client(ctx)
    try:
        result = asyncio.run(client.request("GET", "/api/v1/nodes", params=params))
    except Exception as e:
        handle_error(ctx, e)
        return

    raise_on_envelope_error(ctx, result)

    if ctx.json_mode:
        click.echo(format_json(result, compact=True))
        return

    data = result.get("data") or []
    if not data:
        click.echo("No results found.")
        return
    click.echo(format_table(data, columns=["id", "title", "assetType"]))
    total = (result.get("metadata") or {}).get("total_count")
    if isinstance(total, int) and total > len(data):
        click.echo(f"Showing {len(data)} of {total}. Narrow the query to see more.")
