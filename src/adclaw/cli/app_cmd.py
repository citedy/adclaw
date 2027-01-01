# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
import os
import re

import click
import uvicorn

from ..constant import ACTIVE_SKILLS_DIR, LOG_LEVEL_ENV
from ..config.utils import write_last_api
from ..utils.logging import setup_logger, SuppressPathAccessLogFilter


def _let_self_setup_sign_in() -> None:
    """Skills are copied once, so an older copy calls the API without the password."""
    path = ACTIVE_SKILLS_DIR / "self-setup" / "SKILL.md"
    try:
        text = path.read_text(encoding="utf-8")
        if "adclaw password" not in text:
            # Only calls to this AdClaw: the password must not reach another site.
            text = re.sub(
                r"curl -s (?=(-X [A-Z]+ )?http://(localhost|127\.0\.0\.1):\d+/api/)",
                'curl -s -H "Authorization: Bearer $(adclaw password)" ',
                text,
            )
            path.write_text(text, encoding="utf-8")
    except FileNotFoundError:
        pass
    except OSError as error:
        click.echo(f"Could not update the self-setup skill: {error}", err=True)


@click.command("app")
@click.option(
    "--host",
    default="127.0.0.1",
    show_default=True,
    help="Bind host",
)
@click.option(
    "--port",
    default=8088,
    type=int,
    show_default=True,
    help="Bind port",
)
@click.option("--reload", is_flag=True, help="Enable auto-reload (dev only)")
@click.option(
    "--workers",
    default=1,
    type=int,
    show_default=True,
    help="Worker processes",
)
@click.option(
    "--log-level",
    default="info",
    type=click.Choice(
        ["critical", "error", "warning", "info", "debug", "trace"],
        case_sensitive=False,
    ),
    show_default=True,
    help="Log level",
)
@click.option(
    "--hide-access-paths",
    multiple=True,
    default=("/console/push-messages",),
    show_default=True,
    help="Path substrings to hide from uvicorn access log (repeatable).",
)
def app_cmd(
    host: str,
    port: int,
    reload: bool,
    workers: int,
    log_level: str,
    hide_access_paths: tuple[str, ...],
) -> None:
    """Run AdClaw FastAPI app."""
    # Persist last used host/port for other terminals
    write_last_api(host, port)
    _let_self_setup_sign_in()
    os.environ[LOG_LEVEL_ENV] = log_level
    setup_logger(log_level)
    from ..app.access import report_access

    report_access()
    if log_level in ("debug", "trace"):
        from .main import log_init_timings

        log_init_timings()

    paths = [p for p in hide_access_paths if p]
    if paths:
        logging.getLogger("uvicorn.access").addFilter(
            SuppressPathAccessLogFilter(paths),
        )

    uvicorn.run(
        "adclaw.app._app:app",
        host=host,
        port=port,
        reload=reload,
        workers=workers,
        log_level=log_level,
    )
