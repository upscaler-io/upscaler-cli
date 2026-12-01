"""manual command: read the Upscaler user manual."""

import asyncio

import click

from upscaler_cli.cli.context import pass_context
from upscaler_cli.cli.helpers import handle_error, raise_on_envelope_error


@click.command("manual")
@click.argument("section_id", required=False)
@pass_context
def manual(ctx, section_id):
    """Read the Upscaler user manual.

    Without SECTION_ID, list the sections. With it, print that section as markdown.

    Examples:
        upscaler manual
        upscaler manual 02-documents-and-registers
        upscaler --json manual
    """
    from upscaler_cli.cli.helpers import make_client
    from upscaler_cli.formatters.json_fmt import format_json
    from upscaler_cli.formatters.table import format_table

    params = {"section_id": section_id} if section_id else None

    client = make_client(ctx)
    try:
        result = asyncio.run(client.request("GET", "/api/v1/manual", params=params))
    except Exception as e:
        handle_error(ctx, e)
        return

    raise_on_envelope_error(ctx, result)

    if ctx.json_mode:
        click.echo(format_json(result, compact=True))
        return

    data = result.get("data") or {}
    if section_id:
        click.echo(data.get("content", ""))
        return

    sections = data.get("sections") or []
    if not sections:
        click.echo("No sections found.")
        return
    click.echo(format_table(sections, columns=["section_id", "title"], max_width=60))
    click.echo("\nRun `upscaler manual SECTION_ID` to read a section.")
