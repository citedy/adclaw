# -*- coding: utf-8 -*-
from __future__ import annotations

import click


@click.command("password")
def password_cmd() -> None:
    """Show the password for the web console and the API."""
    from ..app.access import access_password

    password = access_password()
    if password is None:
        raise click.ClickException("This AdClaw does not use its own password.")
    click.echo(password)
