"""Todo management CLI commands."""

import asyncio

import click

from upscaler_cli.cli.context import pass_context
from upscaler_cli.cli.helpers import handle_error, raise_on_envelope_error

TODO_PRIORITIES = ["URGENT", "HIGH", "MEDIUM", "LOW"]

_priority_option = click.option(
    "--priority",
    type=click.Choice(TODO_PRIORITIES, case_sensitive=False),
    default=None,
    help="Priority: URGENT, HIGH, MEDIUM or LOW.",
)

_label_option = click.option(
    "--label",
    "labels",
    multiple=True,
    help="Org tag id to apply as a label; repeat for several.",
)


@click.group("todo")
def todo_group():
    """Manage todos: create, update, close, reopen, delete, raise, clear-raise.

    Examples:
        upscaler todo create --title "Review doc" --assignee user123
        upscaler todo close abc123
        upscaler todo raise abc123 --kind blocked --reason "Waiting on the supplier" --to g_proc
        upscaler todo clear-raise abc123
        upscaler todo delete abc123 --dry-run
    """
    pass


@todo_group.command("create")
@click.option("--title", required=True, help="Todo title.")
@click.option("--description", default=None, help="Todo description (markdown).")
@click.option("--assignee", default=None, help="Assignee user ID.")
@click.option("--due", "due_date", default=None, help="Due date (ISO 8601).")
@click.option(
    "--bookmark-url",
    "bookmark_url",
    default=None,
    help="In-app path the todo's View link points to, e.g. /document/d_123.",
)
@click.option(
    "--private",
    "is_private",
    is_flag=True,
    default=False,
    help="Make the todo private: only its assignees can see it.",
)
@click.option(
    "--asset-id",
    "asset_id",
    default=None,
    help="Id of the asset the todo is about (e.g. d_123). Needs --asset-type.",
)
@click.option(
    "--asset-type",
    "asset_type",
    default=None,
    help="Asset type of --asset-id (raw enum, e.g. document_definition, item).",
)
@_priority_option
@_label_option
@click.option("--dry-run", is_flag=True, help="Preview without creating.")
@pass_context
def todo_create(
    ctx,
    title,
    description,
    assignee,
    due_date,
    bookmark_url,
    is_private,
    asset_id,
    asset_type,
    priority,
    labels,
    dry_run,
):
    """Create a new todo."""
    if bool(asset_id) != bool(asset_type):
        raise click.UsageError("--asset-id and --asset-type must be given together.")

    data = {"title": title}
    if description:
        data["description"] = description
    if assignee:
        data["assignees"] = [assignee]
    if due_date:
        data["dueDateTime"] = due_date
    if bookmark_url:
        data["bookmarkUrl"] = bookmark_url
    if is_private:
        data["isPrivate"] = True
    if asset_id:
        data["assetId"] = asset_id
        data["assetType"] = asset_type
    if priority:
        data["priority"] = priority.upper()
    if labels:
        data["labels"] = list(labels)

    _execute_todo(ctx, "create", data=data, dry_run=dry_run)


@todo_group.command("update")
@click.argument("todo_id")
@click.option("--title", default=None, help="New title.")
@click.option("--description", default=None, help="New description (markdown).")
@click.option("--assignee", default=None, help="New assignee.")
@click.option("--due", "due_date", default=None, help="New due date.")
@click.option(
    "--private/--public",
    "is_private",
    default=None,
    help="Make the todo private (assignees only) or public again.",
)
@_priority_option
@_label_option
@click.option("--dry-run", is_flag=True, help="Preview without updating.")
@pass_context
def todo_update(
    ctx, todo_id, title, description, assignee, due_date, is_private, priority, labels, dry_run
):
    """Update an existing todo."""
    data = {}
    if title:
        data["title"] = title
    if description:
        data["description"] = description
    if assignee:
        data["assignees"] = [assignee]
    if due_date:
        data["dueDateTime"] = due_date
    if is_private is not None:
        data["isPrivate"] = is_private
    if priority:
        data["priority"] = priority.upper()
    if labels:
        data["labels"] = list(labels)

    _execute_todo(ctx, "update", todo_id=todo_id, data=data, dry_run=dry_run)


@todo_group.command("close")
@click.argument("todo_id")
@click.option(
    "--reason",
    default=None,
    help="Why the todo is closed. Required when you are not an assignee (admin override).",
)
@pass_context
def todo_close(ctx, todo_id, reason):
    """Close a todo."""
    data = {"reasonOfClosed": reason} if reason else None
    _execute_todo(ctx, "close", todo_id=todo_id, data=data)


@todo_group.command("reopen")
@click.argument("todo_id")
@pass_context
def todo_reopen(ctx, todo_id):
    """Reopen a closed todo."""
    _execute_todo(ctx, "reopen", todo_id=todo_id)


@todo_group.command("raise")
@click.argument("todo_id")
@click.option(
    "--kind",
    type=click.Choice(["blocked", "escalated"], case_sensitive=False),
    required=True,
    help="blocked or escalated.",
)
@click.option("--reason", required=True, help="Why the todo needs attention.")
@click.option(
    "--to",
    "targets",
    multiple=True,
    help="Group or member id to tell; repeat for several (at most 20).",
)
@pass_context
def todo_raise(ctx, todo_id, kind, reason, targets):
    """Raise a todo as blocked or escalated. Targets can read and comment on it."""
    data = {"kind": kind.upper(), "reason": reason}
    if targets:
        data["targets"] = list(targets)
    _execute_todo(ctx, "raise", todo_id=todo_id, data=data)


@todo_group.command("clear-raise")
@click.argument("todo_id")
@pass_context
def todo_clear_raise(ctx, todo_id):
    """Clear a todo's raise (unblock, or clear the escalation)."""
    _execute_todo(ctx, "clear_raise", todo_id=todo_id)


@todo_group.command("block")
@click.argument("todo_id")
@click.option("--reason", required=True, help="Why the todo is stuck.")
@pass_context
def todo_block(ctx, todo_id, reason):
    """Mark a todo blocked, with a reason. Deprecated: use `todo raise`."""
    _execute_todo(ctx, "block", todo_id=todo_id, data={"reason": reason})


@todo_group.command("unblock")
@click.argument("todo_id")
@pass_context
def todo_unblock(ctx, todo_id):
    """Clear a todo's blocked flag. Deprecated: use `todo clear-raise`."""
    _execute_todo(ctx, "unblock", todo_id=todo_id)


@todo_group.command("delete")
@click.argument("todo_id")
@click.option("--dry-run", is_flag=True, help="Preview without deleting.")
@pass_context
def todo_delete(ctx, todo_id, dry_run):
    """Delete a todo."""
    from upscaler_cli.cli.helpers import confirm_destructive

    if not dry_run and not confirm_destructive("delete", todo_id, ctx.json_mode):
        click.echo("Cancelled.", err=True)
        return

    _execute_todo(ctx, "delete", todo_id=todo_id, dry_run=dry_run)


# Past-tense labels where "<operation>d" does not read.
_DONE = {
    "block": "blocked",
    "unblock": "unblocked",
    "raise": "raised",
    "clear_raise": "raise cleared",
}


def _execute_todo(ctx, operation, todo_id=None, data=None, dry_run=False):
    """Execute a todo operation."""
    from upscaler_cli.cli.helpers import make_client
    from upscaler_cli.formatters.json_fmt import format_json

    payload = {"operation": operation}
    if todo_id:
        payload["id"] = todo_id
    if data:
        payload["data"] = data

    if dry_run:
        if ctx.json_mode:
            click.echo(format_json({"dry_run": True, "payload": payload}, compact=True))
        else:
            click.echo(f"[dry-run] Would {operation} todo:")
            click.echo(format_json(payload))
        return

    client = make_client(ctx)

    try:
        result = asyncio.run(client.request("POST", "/api/v1/todos", json=payload))
    except Exception as e:
        handle_error(ctx, e)
        return

    raise_on_envelope_error(ctx, result)

    if ctx.json_mode:
        click.echo(format_json(result, compact=True))
    else:
        d = result.get("data", {})
        done = _DONE.get(operation, f"{operation}d")
        click.echo(f"Todo {done}: {d.get('id', '')} — {d.get('title', '')}")
